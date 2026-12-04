"""Dry-run check of the PUMP IS IDLE handling (SILENCE) with the simulated AS50 (no hardware).

Usage: python3 test_idle_alarm.py        (about 1.5 min; logs go to a temporary folder)
Checks: the idle tone stays short while TCI holds the pump stopped (before F5, waitingForPeak,
F6, F7), also when the IDLE bit stays set; SILENCE is never sent while another tone condition
is set, the pump runs, or a FAULT is latched (occlusion, volume cap). STOP lag: STATUS keeps
RUNNING for 2-4 s after an ACKed STOP on the bench (2026-12-04); that must not latch a FAULT, a
restart in that window waits, and a pump still RUNNING 8 s after STOP still faults.
Fail-safe (bench ERROR M016015): when the pump goes silent mid-infusion, the model stops counting
infusion from its last answer (no phantom volume, Cp stops rising) and a FAULT follows.
Delivery: a pump that loses about 1 s of flow per rate change (bench 2026-12-04 12:55, TVI 8% short)
must not leave the model ahead of TVI; the model follows TVI and DELIVERY_MISMATCH does not appear.
Pump reset: values the pump kept from an earlier session (rate, VTBI, TVI) are reported at start-up and
cleared with RESETMODE (Programmer's p.29); refused while TCI runs; decrement times are reported.
"""
import argparse
import io
import contextlib
import os
import sys
import tempfile
import threading
import time

TCI = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TCI)
sys.path.insert(0, os.path.dirname(TCI))
os.chdir(TCI)

import tci_as50 as T          # noqa: E402
from sim_as50 import SimAS50  # noqa: E402

T.HERE = tempfile.mkdtemp(prefix="as50_idle_test_")   # keep test logs out of logs/

SPEED = 40.0


def make_args(**kw):
    a = argparse.Namespace(backend="local", server="", interval=10.0, latency=1.5, max_rate=438.0,
                           max_volume=20.0, minutes=None, n_pumps=1, term_every=1e9, remote_wait=30,
                           idle_silence=True)
    for k, v in kw.items():
        setattr(a, k, v)
    return a


def cfg(max_volume=20.0):
    return {"patient": {"id": "", "age": 50, "sex": "male", "weight": 70, "height": 170, "scr": None},
            "model": "propofol:schnider", "drug": "propofol", "site": "effect", "target": 3.0,
            "cpMax": None, "ceAwake": 1.0, "conc": 10.0, "volPresent": None, "maxVolume": max_volume,
            "syringe": "T,60", "custom": None, "tpeakAdjust": None}


def run(script, sticky=False, silence=True, alarm_after=None, max_volume=20.0, label="", stop_lag=3.0,
        failsafe_after=None, prirate_gap=0.0, residual=False):
    clock = T.Clock(SPEED)
    sim = SimAS50(reply_delay=0.15 / SPEED, clock=clock.mono, idle_sticky=sticky, alarm_after=alarm_after,
                  stop_lag=stop_lag, failsafe_after=failsafe_after, prirate_gap=prirate_gap, residual=residual)
    a = make_args(idle_silence=silence, max_volume=max_volume)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        c = T.Controller(a, sim, clock, 1, cfg(max_volume), "SIM")
        c.setup_pump()
        th = threading.Thread(target=c.run, daemon=True)
        th.start()
        while not c.ready:
            time.sleep(0.01)
        marks = []
        c.test_results = []
        c.test_residual0 = c.residual
        for step in script:
            kind, arg, wait_s = step
            if kind is not None:
                ok, msg = c.request(kind, *arg)
                c.test_results.append((kind, ok, msg))
            sil0, tone0 = sim.n_silence, sim.idle_tone_s
            time.sleep(wait_s / SPEED)
            marks.append((kind, arg, wait_s, round(sim.idle_tone_s - tone0, 2), sim.n_silence - sil0,
                          "RUNNING" in sim.flags, c.fault))
        c.test_snap = c.snapshot(full=False)
        c.request("quit")
        th.join(5)
    log = out.getvalue()
    print(f"== {label}: idle raises {sim.idle_raises}, idle tone {sim.idle_tone_s:.1f} s, "
          f"SILENCE {sim.n_silence}, SILENCE with other tone/running {sim.silence_bad}, fault {c.fault!r}")
    for m in marks:
        print("   step", m)
    return sim, c, log


def main():
    # 1) normal TCI day: wait before F5, waitingForPeak stop, pause, stop
    day = [
        (None, (), 150),                          # before F5: Standby > 2 min
        ("target", (3.0, "effect"), 120),         # TCI runs
        ("target", (1.0, "effect"), 300),         # below the peak: pump stops (waitingForPeak)
        ("target", (3.0, "effect"), 60),
        ("pause", (), 150),                       # F6
        ("start", (), 40),                        # F5 resume
        ("stop", (), 150),                        # F7
    ]
    s_on, c_on, log_on = run(day, label="silence ON, IDLE bit clears on PRIST")
    s_off, _, _ = run(day, silence=False, label="silence OFF (--no-idle-silence), baseline")
    s_st, _, log_st = run(day, sticky=True, label="silence ON, IDLE bit sticky (worst case)")
    assert s_on.silence_bad == 0 and s_st.silence_bad == 0
    assert s_off.n_silence == 0
    per_raise_on = s_on.idle_tone_s / max(1, s_on.idle_raises)
    per_raise_st = s_st.idle_tone_s / max(1, s_st.idle_raises)
    print(f"   tone per raise: ON {per_raise_on:.2f} s, sticky {per_raise_st:.2f} s, OFF "
          f"{s_off.idle_tone_s / max(1, s_off.idle_raises):.1f} s")
    assert per_raise_on < T.POLL_S + 1.0 and per_raise_st < T.POLL_S + 1.5, "idle tone not kept short"
    assert "PUMP IS IDLE while stopped on purpose" in log_on

    # 2) occlusion: pump leaves REMOTE, FAULT; no SILENCE afterwards
    occl = [("target", (3.0, "effect"), 60), (None, (), 200)]
    s_oc, c_oc, _ = run(occl, alarm_after=30, label="occlusion 30 s after start")
    assert c_oc.fault and "BLOCKED" in c_oc.fault, c_oc.fault
    assert s_oc.silence_bad == 0
    # 3) software FAULT (volume cap) with the pump still in REMOTE: idle tone left on as a reminder
    cap = [("target", (3.0, "effect"), 400), (None, (), 200)]
    s_cap, c_cap, log_cap = run(cap, max_volume=3.0, label="volume cap 3 mL -> FAULT, pump still REMOTE")
    assert c_cap.fault and "volume cap" in c_cap.fault, c_cap.fault
    assert s_cap.silence_bad == 0
    assert s_cap.idle_tone_s > 100, "idle tone should sound while a FAULT is latched"

    # 4) STOP lag: bolus ends with STOP, target set right after; target lowered (STOP) and raised 1 s later
    lag = [("bolus", (20.0,), 17.5), ("target", (3.0, "effect"), 40), ("target", (0.5, "effect"), 1),
           ("target", (3.0, "effect"), 40), ("stop", (), 2), ("start", (), 30), ("stop", (), 20)]
    for lag_s in (3.0, 6.0):      # 6 s: some 2-s poll always lands between the 4-s re-send and the end
        s_l, c_l, log_l = run(lag, stop_lag=lag_s, label=f"STOP lag {lag_s:g} s")
        assert c_l.fault is None, c_l.fault
        assert "RUNNING cleared" in log_l, "lag not seen"
        if lag_s > T.STOP_RESEND_S:
            assert "STOP sent again" in log_l
    s_x, c_x, _ = run(lag[:2] + [(None, (), 30)], stop_lag=12.0, label="STOP lag 12 s (stuck pump)")
    assert c_x.fault and "after STOP" in c_x.fault, c_x.fault

    # 5) fail-safe mid-loading (bench ERROR M016015): pump silent from 30 s after the start
    s_f, c_f, log_f = run([("target", (3.0, "effect"), 120)], failsafe_after=30.0, label="fail-safe 30 s after start")
    assert c_f.fault and "stopped answering" in c_f.fault, c_f.fault
    gap = c_f.model_ml() - (s_f.tvi or 0.0)
    print(f"   model {c_f.model_ml():.3f} mL vs pump TVI {s_f.tvi:.3f} mL (difference {gap:+.3f} mL)")
    assert abs(gap) < 0.6, "model counted infusion after the pump went silent"
    assert any(h.get("source") == "as50-noreply" for h in c_f.history)
    assert "no infusion counted" in log_f

    # 6) under-delivery: 1 s without flow after every rate change while running; model must follow TVI
    s_d, c_d, log_d = run([("target", (3.0, "effect"), 600), ("target", (2.0, "effect"), 120),
                           ("target", (3.5, "effect"), 300)], max_volume=40.0, prirate_gap=1.0,
                          label="1 s flow gap per rate change")
    cmd, mod, tvi = c_d.commanded_ml(), c_d.model_ml(), s_d.tvi
    print(f"   commanded {cmd:.3f} mL, pump TVI {tvi:.3f} mL ({(tvi / cmd - 1) * 100:+.1f}%), "
          f"model {mod:.3f} mL ({mod - tvi:+.3f}), {c_d.n_reconciled} TVI reconciliations")
    assert c_d.fault is None, c_d.fault
    assert cmd - tvi > 0.3, "the sim should lose volume with the flow gap"
    assert abs(mod - tvi) < 0.15, "model does not follow TVI"
    assert "DELIVERY_MISMATCH" not in log_d, "DELIVERY_MISMATCH still raised"

    # 7) pump reset: leftovers from an earlier session, cleared with RESETMODE; refused while running
    s_r, c_r, log_r = run([("pumpreset", (), 5), ("target", (3.0, "effect"), 120), ("pumpreset", (), 5),
                           ("stop", (), 20), ("pumpreset", (), 10)], residual=True, max_volume=40.0,
                          label="pump reset (leftover rate 48.5, VTBI 37, TVI 12.3)")
    print(f"   kept at start-up {c_r.test_residual0}; results {[(k, ok) for k, ok, _ in c_r.test_results]}")
    r = dict(c_r.test_residual0 or {})
    assert r.get("tvi") == 12.3 and r.get("rate") == 48.5 and r.get("vtbi") == 37.0, r
    oks = [ok for k, ok, _ in c_r.test_results if k == "pumpreset"]
    assert oks == [True, False, True], c_r.test_results
    assert c_r.residual is None and c_r.fault is None, (c_r.residual, c_r.fault)
    assert s_r.tvi is None and s_r.v["PRIVTBI"] == "---" and s_r.v["MODE"] == "1", (s_r.tvi, s_r.v)
    assert "pump reset (RESETMODE)" in log_r and log_r.count("new case") >= 2
    print(f"   decrement (min) {c_r.test_snap['decrement']}")

    s_t, c_t, _ = run([("target", (3.0, "effect"), 300)], label="decrement times while running")
    dm = c_t.test_snap["decrement"]["min"]
    print(f"   decrement 50/70/80 % after 5 min at Ce 3: {[round(x, 2) for x in dm]} min")
    assert all(x is not None and x > 0 for x in dm) and dm[0] < dm[1] < dm[2], dm
    print("ALL IDLE CHECKS OK")


if __name__ == "__main__":
    main()
