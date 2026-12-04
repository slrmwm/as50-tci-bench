"""In-process AS50 simulator for dry runs of tci_as50.py (no serial port).

NOT a model of the real pump. It exposes the same query()/command()/status()
surface as as50.AS50 and imitates what the bench tests of 2026-12-02/03
showed: Computer Control (REMOTE) mode, MODE=1 (mL/hr), MAXRATE 438 and
MINRATE 0.2 for a 60 mL syringe, TVI "----" until something is infused, a
stop at VTBI, and a stop after TMR seconds of silence (COMMTIMEOUT).

Options let a dry run exercise the controller's fault paths:
  reject_rate_change_running  PRIRATE while RUNNING answers REJECT (forces STOP/PRIRATE/PRIST)
  alarm_after                 seconds after the first PRIST: LINE OCCLUDED (BLOCKED), stop
  reply_delay                 seconds per transaction (the real pump answers in ~0.2 s)
  idle_sticky                 IDLE status bit stays set after a restart (App. B: reset only by a keypress)
  stop_lag                    seconds STATUS still shows RUNNING after an ACKed STOP, with no delivery
                              (bench 2026-12-04, V7.01.05: 2-4 s; default 3)
  failsafe_after              seconds after the first PRIST: fail-safe (like ERROR M016015 on the bench,
                              2026-12-04): motor stops, the pump never answers again (AS50Timeout)
  prirate_gap                 seconds of no flow after each PRIRATE accepted while running (the bench
                              run of 2026-12-04 12:55 lost about 8% of the commanded volume in maintenance,
                              roughly 1 s per rate change, estimated); TVI shows what really went in

PUMP IS IDLE (Operator's Manual 07-19-B3-430 pp.19, 78, 81; Programmer's Manual App. B, p.30):
in Standby the sim raises IDLE 15 s after an infusion stops and 2 min after entering Standby,
then every 2 min, with a continuous tone (IDLE ALARM Y, the factory default) and no keypad-lock
muting (worst case). SILENCE mutes the tone for 2 min; a new IDLE raise sounds again.
idle_tone_s counts the seconds the idle tone sounded; silence_bad counts SILENCE commands that
arrived while another tone condition was set or the pump was running (should stay 0).
"""
from __future__ import annotations

import threading
import time

from as50 import AS50Reject, AS50Timeout, TONE_FLAGS, decode_status, STATUS_BITS  # reuse the real decoder

_FLAG_POS = {v: k for k, v in STATUS_BITS.items()}


def encode_status(flags) -> str:
    digits = [0] * 8
    for f in flags:
        d, bit = _FLAG_POS[f]
        digits[d - 1] |= 1 << bit
    return "".join(f"{v:X}" for v in digits)


class SimAS50:
    def __init__(self, maxrate="438", minrate=".2", reply_delay=0.15, reject_rate_change_running=False,
                 alarm_after=None, speed=1.0, clock=time.monotonic, idle_sticky=False, stop_lag=3.0,
                 failsafe_after=None, prirate_gap=0.0, residual=False):
        self.flags = {"REMOTE"}
        self.v = {"DEV": "AS50,SIM", "SYRINGE": "-,--", "MODE": "---", "PRIRATE": "---", "PRIVTBI": "---",
                  "TMR": "60,1", "MAXRATE": maxrate, "MINRATE": minrate}
        self.tvi = None            # "----" until infusion starts
        self.vtbi_left = None
        if residual:               # left programmed by an earlier session (the pump keeps it while powered)
            self.v.update({"MODE": "1", "SYRINGE": "T,60", "PRIRATE": "48.5", "PRIVTBI": "37"})
            self.tvi, self.vtbi_left = 12.3, 24.7
        self.reply_delay = reply_delay
        self.reject_running = reject_rate_change_running
        self.alarm_after = alarm_after
        self.started_at = None
        self.clock = clock
        self.t_last = clock()
        self.t_msg = clock()
        self.lock = threading.Lock()
        self.log = lambda *a: None
        self.stop_lag = stop_lag
        self.run_shadow_until = -1e18   # STATUS shows RUNNING until then after a STOP
        self.failsafe_after = failsafe_after
        self.dead = False               # fail-safe: no more replies, motor stopped
        self.prirate_gap = prirate_gap
        self.flow_from = -1e18          # no flow before this time (after a PRIRATE while running)
        # PUMP IS IDLE
        self.idle_sticky = idle_sticky
        self.standby_since = self.t_last
        self.stopped_at = None          # last run -> Standby transition caused by a stop
        self.idle_next = None           # list of pending raise times
        self._plan_idle(from_stop=False)
        self.idle_tone = False          # idle condition wants a tone
        self.silenced_until = -1e18
        self.idle_tone_s = 0.0
        self.idle_raises = 0
        self.n_silence = 0
        self.silence_bad = 0

    def _plan_idle(self, from_stop):
        t0 = self.clock() if from_stop else self.standby_since
        self.idle_next = ([t0 + 15.0] if from_stop else []) + [t0 + 120.0]

    def _to_standby(self, now, from_stop=True):
        self.standby_since = now
        self.stopped_at = now
        self._plan_idle(from_stop)

    # ------------------------------------------------------------ physics
    def _tick(self):
        now = self.clock()
        dt = now - self.t_last
        t_prev = self.t_last
        self.t_last = now
        if "RUNNING" not in self.flags:
            # idle tone between t_prev and now: integrate piecewise over raises and silence expiry
            t = t_prev
            while self.idle_next and self.idle_next[0] <= now:
                tr = self.idle_next.pop(0)
                if self.idle_tone and t < tr:
                    self.idle_tone_s += max(0.0, tr - max(t, self.silenced_until))
                t = max(t, tr)
                self.flags.add("IDLE")
                self.idle_tone = True
                self.idle_raises += 1
                self.silenced_until = -1e18          # a new raise sounds even during a silence (p.30)
                if not self.idle_next:
                    self.idle_next.append(tr + 120.0)
            if self.idle_tone:
                self.idle_tone_s += max(0.0, now - max(t, self.silenced_until))
        tmo = int(self.v["TMR"].split(",")[0])
        if "REMOTE" in self.flags and now - self.t_msg > tmo:
            if "RUNNING" in self.flags:
                self._to_standby(now)
            self.flags.discard("RUNNING")
            self.flags.add("COMMTIMEOUT")
            self.flags.discard("REMOTE")
        if "RUNNING" in self.flags and self.v["PRIRATE"] not in ("---", ""):
            vol = float(self.v["PRIRATE"]) * max(0.0, now - max(t_prev, self.flow_from)) / 3600.0
            if self.vtbi_left is not None:
                vol = min(vol, self.vtbi_left)
                self.vtbi_left -= vol
                if self.vtbi_left <= 1e-9:
                    self.flags.discard("RUNNING")
                    self.flags.add("COMPLETE")
                    self._to_standby(now)
            self.tvi = (self.tvi or 0.0) + vol
        if self.alarm_after is not None and self.started_at is not None and now - self.started_at > self.alarm_after:
            if "RUNNING" in self.flags:
                self._to_standby(now)
            self.flags.discard("RUNNING")
            self.flags.add("BLOCKED")
            self.flags.discard("REMOTE")
            self.alarm_after = None
        if (self.failsafe_after is not None and self.started_at is not None
                and now - self.started_at > self.failsafe_after and not self.dead):
            self.dead = True
            self.flags.discard("RUNNING")
            self.flags.discard("REMOTE")

    def _tvi_text(self):
        if self.tvi is None:
            return "----"
        return f"{self.tvi:.2f}" if self.tvi < 10 else f"{self.tvi:.1f}"

    # ------------------------------------------------------------ as50.AS50 surface
    def transact(self, body: str) -> str:
        with self.lock:
            time.sleep(self.reply_delay)
            self._tick()
            if self.dead:
                raise AS50Timeout("no complete reply within 3.5s (got b'') [sim fail-safe]")
            self.t_msg = self.clock()
            inner = body[1:-1]
            if inner.endswith("?"):
                k = inner[:-1]
                if k == "STATUS":
                    shown = set(self.flags)
                    if self.clock() < self.run_shadow_until:
                        shown.add("RUNNING")       # stale bit after STOP, no delivery
                    return f"STATUS={encode_status(shown)}"
                if k == "TVI":
                    return f"TVI={self._tvi_text()}"
                if k in ("MODE", "MAXRATE", "MINRATE", "PRIRATE") and (self.v["MODE"] == "---" or
                                                                    self.v["SYRINGE"] == "-,--"):
                    return "REJECT06"          # mode + syringe not set (bench 2026-12-03)
                return f"{k}={self.v[k]}" if k in self.v else "REJECT01"
            if "REMOTE" not in self.flags:
                return "REJECT00"
            if inner == "PRIST":
                if self.v["PRIRATE"] in ("---", ""):
                    return "REJECT07"
                self.flags.add("RUNNING")
                self.flags.discard("COMPLETE")
                self.run_shadow_until = -1e18
                self.idle_tone = False               # no longer idle
                self.idle_next = []
                if not self.idle_sticky:
                    self.flags.discard("IDLE")
                if self.started_at is None:
                    self.started_at = self.clock()
                return "ACK"
            if inner == "STOP":
                if "RUNNING" not in self.flags:
                    return "REJECT06"
                self.flags.discard("RUNNING")
                self._to_standby(self.clock())
                self.run_shadow_until = self.clock() + self.stop_lag
                return "ACK"
            if inner == "SILENCE":
                self.n_silence += 1
                if "RUNNING" in self.flags or (self.flags & set(TONE_FLAGS)):
                    self.silence_bad += 1
                self.silenced_until = self.clock() + 120.0
                return "ACK"
            if inner == "CLRTVI":                   # Programmer's p.22; REJECT07 before any infusion (p.34)
                if self.tvi is None:
                    return "REJECT07"
                self.tvi = 0.0
                return "ACK"
            if inner == "RESETMODE":                # p.29: Standby only, program and totals discarded
                if "RUNNING" in self.flags or self.clock() < self.run_shadow_until:
                    return "REJECT16"
                if self.v["MODE"] == "---":
                    return "REJECT06"
                self.v.update({"MODE": "---", "SYRINGE": "-,--", "PRIRATE": "---", "PRIVTBI": "---"})
                self.tvi, self.vtbi_left = None, None
                # all status bits reset except MOUNT, BATTLOW, BATTERY, REMOTE, BATTFAIL, BARREL, FLANGE,
                # PLUNGER (App. B note)
                self.flags &= {"MOUNT", "BATTLOW", "BATTERY", "REMOTE", "BATTFAIL", "BARREL", "FLANGE", "PLUNGER"}
                self.idle_tone = False
                return "ACK"
            if "=" in inner:
                k, val = inner.split("=", 1)
                if k == "PRIRATE":
                    r = float(val)
                    if r > float(self.v["MAXRATE"]) or r < float(self.v["MINRATE"]):
                        return "REJECT05"
                    if self.reject_running and "RUNNING" in self.flags:
                        return "REJECT08"
                    if self.prirate_gap and "RUNNING" in self.flags:
                        self.flow_from = self.clock() + self.prirate_gap
                if k == "PRIVTBI":
                    self.vtbi_left = float(val)
                if k in ("MODE", "SYRINGE", "PRIRATE", "PRIVTBI", "TMR"):
                    self.v[k] = val
                    return "ACK"
                return "REJECT02"
            return "REJECT02"

    def query(self, subject: str) -> str:
        body = self.transact(f"[{subject}?]")
        if body.startswith("REJECT"):
            raise AS50Reject(body[6:], subject + "?")
        return body.split("=", 1)[1]

    def command(self, subject: str, data=None) -> None:
        body = f"[{subject}]" if data is None else f"[{subject}={data}]"
        reply = self.transact(body)
        if reply == "ACK":
            return
        raise AS50Reject(reply[6:], body)

    def status(self):
        return decode_status(self.query("STATUS"))

    def close(self):
        pass
