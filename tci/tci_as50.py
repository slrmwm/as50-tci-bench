#!/usr/bin/env python3
"""AS50 TCI bench controller: stanpumpR TCI API (or its local port) driving a Baxter AS50.

BENCH / WATER ONLY. NEVER CONNECT TO A PATIENT. Not validated for clinical use;
the AS50 programmer's manual makes the user responsible for validating any
remote-control software.

What it does
  * Every cycle (default 10 s, --interval; STANPUMP, stanpumpR and FauxTCI use 10 s) it sends a
    stanpumpR TCI API v1 request (the whole delivery history, the pump's limits, the target) to
    a backend, and sends PRIRATE only when the answer, rounded down to the AS50 grid, differs
    from the running rate:
      --backend local      tci_engine.py, the Python port (validated against
                           stanpumpR's outputs by test_tci_engine.py); runs every
                           model in tci_pk.py, including Schnider / modified
                           Marsh / Minto, and user-edited parameter sets
      --backend stanpumpr  POST http://127.0.0.1:8000/tci/v1/drugs/{drug}/rate
                           (stanpumpR::run_tci_api); latest models only; the
                           local port runs alongside as a shadow and the
                           difference is shown
  * It applies the answer to the AS50 following the API's safety contract
    (docs/tci-api.md section 7): checks requestId/drug/target/units/now,
    applies at once, holds each command for holdSeconds, then runs the
    fallback rate for at most maxSeconds, then stops and alarms; a non-200
    or late answer is "no response"; a local event (new target) asks at once;
    a lower target below the predicted peak stops the pump at once.
  * It polls the pump every 2 s (STATUS, TVI; read only, a poll never changes the rate): any alarm flag, loss of
    Computer Control (REMOTE), an unexpected stop, three missed replies, the
    volume cap or a rate the pump did not take latches a FAULT: the pump is
    stopped and TCI ends until reset (F8).
  * PUMP IS IDLE: the AS50 sounds it 15 s after a stop, or after 2 min in Standby
    (Operator's Manual 07-19-B3-430 pp.19, 78, 81). TCI stops the pump on purpose (before F5,
    waitingForPeak, F6, F7), so while the pump is in Standby under Computer Control, no
    FAULT is latched and IDLE is its only tone condition, the program sends SILENCE
    (Programmer's Manual p.30): at once, at 16 s and every 2 min after each stop, and every
    30 s. Any other alarm (occlusion, empty, syringe, battery, volume limit, COMM TIMEOUT)
    is never muted, and an alarm that starts later sounds again (p.30). --no-idle-silence
    turns this off.
  * Optional local limits, applied after the API answer and only ever lowering
    the rate: Cp_max (plasma ceiling, Ctrl+M).
  * One or two AS50s (--port2, --pumps 2 with --sim, or "+ pump 2" on the status
    screen while running), each with its own drug, model, syringe, target and log.

  * Predicted BIS (optional, F2 "PD Model"): tci_pd.py draws a population model's typical
    BIS for the delivered history (propofol: Eleveld 2018; remimazolam: Eleveld 2025 with its
    metabolite). It is shown and logged only; it never enters the rate calculation.
  * PK/PD simulator (F3, http://127.0.0.1:8765/pkpd): what-if curves for a dosing plan
    (tci_pkpd.py via POST /api/simulate and /api/plan). Pure calculation: those two
    endpoints never read or change a pump or the controller's state.

Status screen http://127.0.0.1:8765/ (localhost only), laid out like a TCI
workstation, with keys:
  F2 drug information (patient covariates, drug, PK model and parameters, PD model,
     syringe, Cp_max, Ce_awake, volume cap)     F3 PK/PD simulator     F4 switch pump 1/2
  F5 start / resume   F6 pause   F7 stop (target 0)   F8 reset (clear a fault,
     or start a new case when stopped)
  Ctrl+E effect-site target   Ctrl+P plasma target   Ctrl+S switch syringe
  Ctrl+B bolus   Ctrl+M Cp_max   Ctrl+W Ce_awake    F11 event recorder   F12 history
  F10 terminal record (the terminal's notices, warnings and command results)

Terminal: a status line every few seconds; commands on stdin (active pump)
  t 3.5 [plasma|effect]   new target (0 stops)      stop    stop now (target 0)
  start | pause | reset   bolus 20 (mg or mcg)      p 2     switch to pump 2
  s   details             q  quit (stops the pumps)
Logs: logs/<session>[_p2].csv (1 row/s) and .jsonl (every cycle and event).

Pump setup (real pump): power-cycle, load the syringe filled with WATER, start
this program, THEN press REMOTE CONTROL Y and LOCK on the pump while the
program is polling (the pump drops Computer Control after 60 s of silence). The
program sets TMR=10,2 just before its control loop starts, so the pump stops by
itself if this program stops talking for 10 s.

Examples
  python3 tci_as50.py --sim --speed 10 --model propofol:schnider
       (then F2 / Ctrl+E / F5 on the status screen)
  python3 tci_as50.py --sim --speed 20 --minutes 30 --model propofol:schnider --target 3
  python3 tci_as50.py --sim --pumps 2 --model propofol:schnider --model2 remifentanil:minto
  python3 tci_as50.py --port /dev/cu.usbserial-XXXX --model propofol:eleveld --target 3 \\
       --conc 10 --max-volume 50 --age 50 --weight 70 --height 170 --sex male
"""
from __future__ import annotations

import argparse
import copy
import csv
import datetime
import glob
import json
import math
import os
import queue
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import socketserver
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))      # as50.py lives one folder up

import tci_engine as E                          # noqa: E402
import tci_pd as PD                             # noqa: E402
import tci_pk as P                              # noqa: E402
import tci_pkpd as SIM                          # noqa: E402
from as50 import (ALARM_FLAGS, TONE_FLAGS, AS50Error, AS50Reject, AS50Timeout,  # noqa: E402
                  decode_status, fmt_rate)

__version__ = "0.8.0"                          # see ../CHANGELOG.md
BANNER = "BENCH / WATER ONLY - NOT FOR PATIENT USE"
EVENT_FIELDS = ("type", "sign", "drug", "amount", "unit", "text", "bis")   # F11 record (bis: typed by hand)

DRUG_NAMES = {"propofol": "Propofol", "remifentanil": "Remifentanil", "sufentanil": "Sufentanil",
              "remimazolam": "Remimazolam"}
DEFAULT_CONC = {"propofol": 10.0, "remifentanil": 50.0, "sufentanil": 5.0, "remimazolam": 2.5}
# Default awake concentration shown for wake-up time; only a starting value, set it with Ctrl+W.
DEFAULT_CE_AWAKE = {"propofol": 1.0, "remifentanil": 1.0, "sufentanil": 0.1, "remimazolam": 0.2}
# SYRINGE=<maker>,<size>: B Becton Dickinson, M Monoject, T Terumo (programmer's manual; the pump
# answers REJECT15 if the code does not match the mounted syringe). Only T,60 was bench-tested.
SYRINGE_MAKERS = {"B": "Becton Dickinson", "M": "Monoject", "T": "Terumo"}
SYRINGE_SIZES = [10, 20, 30, 50, 60]
PARAM_KEYS = ("v1", "k10", "k12", "k13", "k21", "k31", "ke0")
# PUMP IS IDLE (see Controller._quiet_idle). The pump raises it 15 s after an infusion stops
# without a keypress and after 2 min in Standby (Operator's Manual 07-19-B3-430 pp.78, 81); with
# IDLE ALARM N it beeps 15 times every 2 min (p.65). SILENCE mutes a tone for 2 min (p.30).
IDLE_TRIGGERS_S = (15.0, 120.0)     # s after the pump entered Standby
IDLE_REPEAT_S = 120.0               # later repeats, every 2 min
IDLE_SILENCE_EVERY = 30.0           # s; keeps the 2-min silence alive with margin
# Bench 2026-12-04 (V7.01.05): after an ACKed STOP the pump keeps the STATUS RUNNING bit for 2-4 s
# (a second STOP 3.2 s later was answered REJECT07, i.e. already stopped; TVI showed no extra
# delivery). Inside these windows a stale RUNNING bit is not a FAULT; past them it is.
STOP_SETTLE_S = 8.0                 # RUNNING may linger this long after STOP (STOP re-sent at 4 s)
STOP_RESEND_S = 4.0
START_SETTLE_S = 3.0                # RUNNING may be missing this long after PRIST
# Polling. Bench runs 2026-12-04 kept ending in fail-safe ERROR M016015 ("sys task failed to wake
# up OR serial communication overrun", Service Manual §6.4 p.6-9); the pump then stops talking
# (Programmer's p.19). Suspected trigger: message load, so poll every 2 s (STATUS + TVI) with a
# quiet gap between messages (as50.AS50.min_gap). TMR=10,2 still gets a message well within 10 s.
MAX_PUMPS = 2                       # AS50s driven at once (one serial adapter each)
DECREMENT_PCTS = (50, 70, 80)       # decrement times shown on the status screen, % fall from now
POLL_S = 2.0
# If the pump has not answered for this long while it should be running, the model (screen, CSV,
# volume) counts no infusion from the last answer: a pump in fail-safe has stopped its motor.
COMM_STALE_S = POLL_S + 1.5
# The pump's own totaliser (TVI) is the truth for what went in. In the bench run of 2026-12-04
# 12:55 (V7.01.05) TVI fell about 8% behind the commanded rates during maintenance, when PRIRATE
# changes every 10-20 s (roughly 1 s of lost flow per change; estimated, TVI reads 0.1 mL steps).
# So each time TVI ticks to a new value (at most every RECONCILE_MIN_S) the commanded rate for the
# time since the last tick is replaced by a 'delivered' history segment of the TVI difference, the
# stanpumpR TCI API way of reporting what the pump really gave (docs/tci-api.md history events).
RECONCILE_MIN_S = 10.0


# --------------------------------------------------------------- AS50 rate grid
def as50_floor(ml_h: float) -> float:
    """Round DOWN to what PRIRATE can carry (3 digits: >=100 integer, >=10 0.1, else 0.01)."""
    if ml_h <= 0:
        return 0.0
    q = 1.0 if ml_h >= 100 else (0.1 if ml_h >= 10 else 0.01)
    k = math.floor(ml_h / q + 1e-9)
    v = round(k * q, 2)
    if v > ml_h + 1e-9:
        v = round((k - 1) * q, 2)
    return v


# --------------------------------------------------------------- clock
# Log times follow internet time: at start-up (real pump only) one SNTP query (RFC 4330) measures how
# far the Mac clock is off; from 0.5 s off, every timestamp this program writes is corrected by it.
NTP_SERVERS = ("time.apple.com", "time.google.com")
NTP_FIX_S = 0.5
CLOCK_OFFSET = 0.0          # internet time - Mac time, seconds


def ntp_offset(timeout=1.5):
    """(offset_s, server): internet time minus Mac time from one SNTP query; (None, reason) when offline."""
    import socket
    import struct
    why = "no server"
    for host in NTP_SERVERS:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.settimeout(timeout)
                t1 = time.time()
                s.sendto(b"\x1b" + 47 * b"\0", (host, 123))        # LI 0, version 3, mode 3 (client)
                data = s.recvfrom(48)[0]
                t4 = time.time()
            if len(data) < 48 or data[1] == 0:                     # stratum 0: unsynchronized / kiss-o'-death
                raise OSError("unusable reply")
            sec2, frac2, sec3, frac3 = struct.unpack("!IIII", data[32:48])
            t2 = sec2 - 2208988800 + frac2 / 2 ** 32
            t3 = sec3 - 2208988800 + frac3 / 2 ** 32
            return ((t2 - t1) + (t3 - t4)) / 2, host
        except OSError as e:
            why = f"{host}: {e}"
    return None, why


def wall() -> float:
    """Seconds since the epoch on internet time (the Mac clock plus CLOCK_OFFSET)."""
    return time.time() + CLOCK_OFFSET


def local_time(secs: float, sep: str = "T") -> str:
    """Log timestamp in the Mac's time zone with its offset, e.g. 2026-12-04T12:51:03.123+09:00.
    (The dosing history sent to the TCI engine stays in UTC 'Z', as the engine requires.)"""
    return datetime.datetime.fromtimestamp(secs).astimezone().isoformat(sep=sep, timespec="milliseconds")


TZ_LABEL = time.strftime("%Z, UTC%z")


class Clock:
    """Monotonic-derived wall clock (API section 7 rule 9); `speed` > 1 only for --sim dry runs."""

    def __init__(self, speed=1.0):
        self.speed = speed
        self.wall0 = wall()
        self.mono0 = time.monotonic()

    def now(self) -> float:
        return self.wall0 + (time.monotonic() - self.mono0) * self.speed

    def mono(self) -> float:
        return (time.monotonic() - self.mono0) * self.speed

    def sleep(self, s: float):
        if s > 0:
            time.sleep(s / self.speed)


class Fault(Exception):
    pass


class ConfigError(ValueError):
    pass


# --------------------------------------------------------------- configuration
def _num(x, name, lo=None, hi=None, allow_none=False):
    if x is None or x == "":
        if allow_none:
            return None
        raise ConfigError(f"{name}: 값이 없습니다")
    try:
        v = float(x)
    except (TypeError, ValueError):
        raise ConfigError(f"{name}: 숫자가 아닙니다 ({x!r})") from None
    if not math.isfinite(v):
        raise ConfigError(f"{name}: 유한한 숫자가 아닙니다")
    if lo is not None and v < lo:
        raise ConfigError(f"{name}: {lo:g} 이상이어야 합니다")
    if hi is not None and v > hi:
        raise ConfigError(f"{name}: {hi:g} 이하여야 합니다")
    return v


def history_ml(history, t):
    """mL given by time t: rate changes (mL/hr), with 'delivered' segments (mL, from-to) replacing
    the rate wherever they apply, as the TCI engine reads a history. Concentration-free."""
    import bisect
    rates = sorted((E.parse_time(h["time"]), float(h["rate"])) for h in history if "rate" in h)
    segs = sorted((E.parse_time(h["from"]), E.parse_time(h["to"]), float(h["delivered"]))
                  for h in history if "delivered" in h)
    ml = 0.0
    for a, b, d in segs:
        if b <= a:
            ml += d if a <= t else 0.0
        elif a < t:
            ml += d * (min(t, b) - a) / (b - a)
    iv = [(a, b) for a, b, _ in segs if b > a]
    ends = [b for _, b in iv]
    for k, (ts, r) in enumerate(rates):
        te = min(rates[k + 1][0] if k + 1 < len(rates) else t, t)
        if te <= ts or r == 0:
            continue
        cov = 0.0
        for a, b in iv[bisect.bisect_right(ends, ts):]:
            if a >= te:
                break
            cov += min(te, b) - max(ts, a)
        ml += r * (te - ts - cov) / 3600.0
    return ml


def serial_ports():
    """USB-RS232 adapters for '+ 펌프 2 연결': macOS cu.* names, Linux ttyUSB*/ttyACM* (pl2303, ftdi_sio,
    ch341, cp210x, cdc_acm), Windows COM ports that have a USB id (pyserial's list_ports). Linux by-id
    links are skipped so one adapter is not listed twice."""
    if sys.platform == "win32":
        try:
            from serial.tools import list_ports
        except ImportError:
            return []
        ports = [p.device for p in list_ports.comports() if p.vid is not None]
        return sorted(ports, key=lambda d: (len(d), d))      # COM3 before COM10
    pats = ["/dev/cu.usbserial*", "/dev/cu.usbmodem*", "/dev/cu.PL2303*", "/dev/ttyUSB*", "/dev/ttyACM*"]
    return sorted({p for pat in pats for p in glob.glob(pat)})


def port_key(port):
    """Same adapter, same key: the real path on macOS/Linux (links), the upper-case COM name on Windows."""
    if sys.platform == "win32":
        return str(port).upper().replace("\\\\.\\", "")
    return os.path.realpath(port)


def make_tracer(port, tag=""):
    """Serial trace: one line per message to/from the pump (logs/serial_<time>.log), so the last
    exchange before a fail-safe (e.g. ERROR M016015) can be read afterwards."""
    os.makedirs(os.path.join(HERE, "logs"), exist_ok=True)
    path = os.path.join(HERE, "logs", time.strftime("serial_%Y%m%d_%H%M%S") + (f"_{tag}" if tag else "") + ".log")
    f = open(path, "a", buffering=1, encoding="utf-8")
    f.write(f"# AS50 serial trace, port {port}; times are local ({TZ_LABEL}), internet-time corrected by "
            f"{CLOCK_OFFSET:+.3f} s\n")
    lock = threading.Lock()

    def log(kind, *args):
        t = local_time(wall())[11:23]
        parts = ["".join(chr(c) if 32 <= c < 127 else f"\\x{c:02x}" for c in a)
                 if isinstance(a, (bytes, bytearray)) else str(a) for a in args]
        with lock:
            f.write(f"{t} {kind} {' '.join(parts)}\n")
    print(f"   serial trace: {path}", flush=True)
    return log


def normalize_config(cfg: dict, hard_max_volume: float, backend: str) -> dict:
    """Validate a configuration dict (from the F2 dialog or the command line). Returns a clean copy."""
    c = copy.deepcopy(cfg)
    p = c.setdefault("patient", {})
    p["id"] = str(p.get("id") or "")[:40]
    p["age"] = _num(p.get("age"), "Age", 0, 120)
    p["weight"] = _num(p.get("weight"), "Weight", 1, 300)
    p["height"] = _num(p.get("height"), "Height", 30, 250)
    if p.get("sex") not in ("male", "female"):
        raise ConfigError("Sex: male 또는 female")
    p["scr"] = _num(p.get("scr"), "Serum creatinine", 0, 30, allow_none=True)
    model = c.get("model")
    if model not in P.MODELS:
        raise ConfigError(f"PK model {model!r} 없음")
    if model in P.SIM_ONLY_MODELS:
        raise ConfigError(f"PK model {model}은 시뮬레이터(F3) 비교용입니다. 펌프에는 쓰지 않습니다")
    drug = P.MODELS[model][0]
    if c.get("drug") not in (None, drug):
        raise ConfigError(f"PK model {model}은 {c.get('drug')}용이 아닙니다")
    c["drug"] = drug
    if c.get("site") not in ("effect", "plasma"):
        raise ConfigError("Inf.Regimen: effect 또는 plasma")
    upper = P.DRUG_LIBRARY[drug]["upper"]
    c["target"] = _num(c.get("target"), "Target", 0, 5 * upper, allow_none=True)
    c["cpMax"] = _num(c.get("cpMax"), "Cp_max", 0, None, allow_none=True) or None
    c["ceAwake"] = _num(c.get("ceAwake"), "Ce_awake", 0, None, allow_none=True)
    if c["ceAwake"] is None:
        c["ceAwake"] = DEFAULT_CE_AWAKE[drug]
    c["conc"] = _num(c.get("conc"), "Syringe conc", 0.001, 10000)
    c["volPresent"] = _num(c.get("volPresent"), "Vol.Present", 0, 100, allow_none=True) or None
    c["maxVolume"] = _num(c.get("maxVolume"), "부피 상한", 0.1, hard_max_volume)
    syr = str(c.get("syringe") or "")
    mk, _, sz = syr.partition(",")
    if mk not in SYRINGE_MAKERS or not sz.isdigit() or not (1 <= int(sz) <= 60):
        raise ConfigError(f"Syringe {syr!r}: 제조사 B/M/T, 크기 1-60 mL")
    c["syringe"] = f"{mk},{int(sz)}"
    custom = c.get("custom")
    if custom:
        c["custom"] = {k: _num(custom.get(k), k, 0) for k in PARAM_KEYS}
        if c["custom"]["v1"] <= 0 or c["custom"]["k10"] <= 0:
            raise ConfigError("V1과 k10은 0보다 커야 합니다")
        for a, b in (("k12", "k21"), ("k13", "k31")):
            if (c["custom"][a] > 0) != (c["custom"][b] > 0):
                raise ConfigError(f"{a}와 {b}는 둘 다 0이거나 둘 다 0보다 커야 합니다")
    else:
        c["custom"] = None
    c["tpeakAdjust"] = _num(c.get("tpeakAdjust"), "Tpeak_obs", 0.1, 30, allow_none=True)
    # "opioids present" is a covariate of the paper-form remimazolam model only (tci_pk.OPIOID_MODELS)
    c["opioids"] = bool(c.get("opioids")) and model in P.OPIOID_MODELS
    # predicted BIS: display only, and only next to the PK model it was estimated with
    pd = c.get("pd") or None
    if pd in ("none", "None"):
        pd = None
    if pd is not None:
        if pd not in PD.PD_MODELS or model not in PD.PD_MODELS[pd]["pk"]:
            raise ConfigError(f"PD model {pd!r}은 PK model {model}과 함께 쓸 수 없습니다")
        if c["custom"]:
            raise ConfigError("PD model은 PK 파라미터를 직접 고친 설정에는 쓸 수 없습니다 (모델 자체 값일 때만)")
    c["pd"] = pd
    if backend == "stanpumpr":
        api_key = P.API_DEFAULT_MODEL[drug]
        if model != api_key or c["custom"] or c["tpeakAdjust"]:
            raise ConfigError(f"--backend stanpumpr는 stanpumpR 자체 모델({api_key})만, 파라미터 수정 없이 씁니다. "
                              f"다른 모델은 --backend local로 실행하세요")
    return c


def build_K(cfg: dict) -> dict:
    """Configuration -> engine kinetics. A user-edited parameter set or a tPeak-adjusted ke0
    replaces the model's own values (build_kinetics from tci_pk, unchanged)."""
    p = cfg["patient"]
    K = P.resolve_model(cfg["model"], p["weight"], p["height"], p["age"], p["sex"],
                        opioids=bool(cfg.get("opioids")))
    custom, tp = cfg.get("custom"), cfg.get("tpeakAdjust")
    if not custom and not tp:
        K["edited"] = False
        return K
    src = custom or {k: K["params"][k] for k in PARAM_KEYS}
    v1 = src["v1"]
    k10, k12, k13, k21, k31 = (src[k] for k in ("k10", "k12", "k13", "k21", "k31"))
    pk = dict(v1=v1, v2=k12 * v1 / k21 if k21 > 0 else 0.0, v3=k13 * v1 / k31 if k31 > 0 else 0.0,
              cl1=k10 * v1, cl2=k12 * v1, cl3=k13 * v1)
    if tp:
        K2 = P.build_kinetics(pk, tpeak=tp)
        how = f"ke0 from Tpeak_obs {tp:g} min"
    else:
        if not src["ke0"] > 0:
            raise ConfigError("ke0는 0보다 커야 합니다 (또는 ke0 adjust by tpeak)")
        K2 = P.build_kinetics(pk, ke0=src["ke0"])
        how = "user-edited parameters"
    for k in ("drug", "group", "massUnits", "concentrationUnits", "opioids"):
        K2[k] = K[k]
    K2["key"] = K["key"]
    K2["pkEdited"] = bool(custom)      # the six PK parameters are no longer the model's own
    K2["label"] = K["label"] + (" (사용자 파라미터)" if custom else "") + (f" (ke0 {K2['ke0']:.3f} from Tpeak {tp:g})" if tp else "")
    K2["reference"] = K["reference"] + f"; {how}"
    K2["edited"] = True
    return K2


def build_PD(cfg: dict, K: dict):
    """The predicted-BIS model of a configuration, or None. A tPeak-adjusted ke0 changes the TCI
    effect site only, so the PD model (which has its own effect site) still applies; user-edited
    PK parameters do not qualify (normalize_config refuses them)."""
    if not cfg.get("pd"):
        return None
    base = K
    if K.get("edited"):                # tPeak-adjusted: rebuild the model's own kinetics for the PD site
        p = cfg["patient"]
        base = P.resolve_model(cfg["model"], p["weight"], p["height"], p["age"], p["sex"],
                               opioids=bool(cfg.get("opioids")))
    return PD.build(cfg["pd"], base, cfg["patient"], opioids=bool(cfg.get("opioids")))


def model_summary(K):
    pr = K["params"]
    return {"key": K["key"], "label": K["label"], "reference": K["reference"], "group": K["group"],
            "edited": K.get("edited", False), "tPeak": K["tPeak"], "ke0": K["ke0"],
            "opioids": K.get("opioids", False),
            "params": {k: pr[k] for k in ("v1", "v2", "v3", "cl1", "cl2", "cl3", "k10", "k12", "k13",
                                           "k21", "k31", "ke0")}}


# --------------------------------------------------------------- controller
class Controller:
    def __init__(self, args, dev, clock, index=1, cfg=None, port_label=""):
        self.a = args
        self.dev = dev
        self.clock = clock
        self.index = index
        self.name = f"Pump{index}"
        self.port_label = port_label
        self.lock = threading.Lock()
        self.cmdq: "queue.Queue[tuple]" = queue.Queue()
        self.n_req = 0
        self.quit = False
        self.ready = False            # setup_pump done, control loop running
        self.setup_error = None       # set-up failed (pump 2 added from the screen): shown, removable
        self.residual = None          # values the pump kept from an earlier session (reset button)
        self.hard_max_volume = args.max_volume

        self.cfg = normalize_config(cfg, self.hard_max_volume, args.backend)
        self._derive(build_K(self.cfg))

        self.history = []
        self.cmd_rate = 0.0           # acknowledged by the pump, mL/hr
        self.running = False
        self.flags = set()
        self.tvi0 = None
        self.tvi = None               # mL since the case started (pump totaliser)
        self.syringe_tvi0 = 0.0       # TVI when the present syringe was loaded
        self._reset_reconcile()
        self.target = None            # None: idle (TCI not started in this case)
        self.paused = False
        self.bolus = None             # {"end": mono, "dose", "vol"} while a bolus runs
        self.fault = None
        self.warnings = []
        self.last_resp = None
        self.last_req_sent = -1e9
        self.next_req = None
        self.hold_until = None
        self.fallback = None          # (rate, maxSeconds)
        self.fallback_until = None
        self.event = False
        self.comm_errors = 0
        self.shadow_diff = None
        self.cpmax_limited = False
        self.series = []
        self.logbuf = []
        self.events = []
        self.t_start = None
        self.t_first = None           # first F5 / target of the case
        self.maxrate = self.minrate = None
        self.rate_change_needs_stop = False   # learned if PRIRATE is refused while RUNNING
        self.standby_since = None     # mono time the pump last entered Standby (for PUMP IS IDLE)
        self.idle_silenced_at = None  # mono time of the last SILENCE in this Standby episode
        self.idle_quiet = False       # SILENCE is being kept up (shown on the status screen)
        self.n_silence = 0
        self.stop_at = None           # mono time of the last ACKed STOP while RUNNING may linger
        self.stop_resent = False
        self.start_at = None          # mono time of the last PRIST
        self.last_ok_t = None         # wall time of the last reply from the pump
        self.comm_gap_t = None        # wall time from which the model counts no infusion (no replies)
        self.comm_gap_tvi = None
        self.silence_failed = 0       # SILENCE answers other than ACK (warned once, then counted)
        self.session = time.strftime("%Y%m%d_%H%M%S")
        self._open_logs()

    # ---------------------------------------------------------- configuration
    def _derive(self, K):
        c = self.cfg
        self.K = K
        self.PD = build_PD(c, K)          # predicted BIS (display and logs only), or None
        self.drug = c["drug"]
        self.mass, self.tunits = K["massUnits"], K["concentrationUnits"]
        self.infusate = {"concentration": c["conc"], "units": f"{self.mass}/mL"}
        self.upper = P.DRUG_LIBRARY[self.drug]["upper"]
        self.site = c["site"]
        self.pt = c["patient"]
        self.max_volume = c["maxVolume"]
        self.syringe_ml = c["volPresent"]
        self.cp_max = c["cpMax"]
        self.ce_awake = c["ceAwake"]

    def _delivered_any(self):
        return any(h.get("rate", 0) > 0 for h in self.history if "rate" in h)

    def _open_logs(self):
        os.makedirs(os.path.join(HERE, "logs"), exist_ok=True)
        suffix = "" if self.index == 1 else f"_p{self.index}"
        name = f"tci_{self.session}{suffix}"
        base = os.path.join(HERE, "logs", name)
        if os.path.exists(base + ".csv"):          # two runs started in the same second
            name = f"tci_{self.session}_{os.getpid()}{suffix}"
            base = os.path.join(HERE, "logs", name)
        self.csvf = open(base + ".csv", "w", newline="", encoding="utf-8")
        self.csvw = csv.writer(self.csvf)
        self.csvw.writerow(["time", "elapsed_s", "target", "site", "cp", "ce", "rate_mlh", "running",
                            "tvi_ml", "model_ml", "phase", "flags", "fault", "state", "dose", "drug", "cmd_ml",
                            "bis_pred"])
        self.jsonl = open(base + ".jsonl", "w", encoding="utf-8")
        self.log_path = base
        self.jsonl.write(json.dumps({"t": local_time(self.clock.now()), "version": __version__, "pump": self.index,
                                     "config": self.cfg, "model": model_summary(self.K),
                                     "pd": PD.summary(self.PD)}) + "\n")

    # ---------------------------------------------------------- logging
    def say(self, msg, level="info"):
        line = f"{local_time(self.clock.now())[11:19]} {self.name if self.a.n_pumps > 1 else ''} {msg}"
        print(("!! " if level != "info" else "   ") + line.replace("  ", " "), flush=True)
        with self.lock:
            self.logbuf.append({"t": local_time(self.clock.now()), "level": level, "msg": msg})
            self.logbuf = self.logbuf[-300:]
        self.jsonl.write(json.dumps({"t": local_time(self.clock.now()), "event": msg, "level": level}) + "\n")
        self.jsonl.flush()

    # ---------------------------------------------------------- pump I/O
    def _ack_time(self):
        t = self.clock.now()
        self.last_ok_t = t
        return t

    def _history_view(self, t):
        """Rate history for the model. While the pump should run but has not answered for
        COMM_STALE_S, add a provisional 0 mL/h from its last answer, so Cp stops rising on the
        screen at once (a fail-safe stops the motor); it disappears if the next reply comes."""
        if not (self.running and self.comm_gap_t is None and self.last_ok_t is not None
                and t - self.last_ok_t > COMM_STALE_S):
            return self.history
        last = max((E.parse_time(h["time"]) for h in self.history if "rate" in h), default=None)
        t0 = self.last_ok_t if last is None else max(self.last_ok_t, last + 0.001)
        return self.history + [{"time": E.format_time(t0), "rate": 0.0, "units": "mL/hr",
                                "source": "as50-noreply"}]

    def _record_rate(self, rate, t):
        ts = E.format_time(t)
        last = [h for h in self.history if "rate" in h or "infusate" in h]
        if last and E.parse_time(last[-1]["time"]) >= E.parse_time(ts):
            ts = E.format_time(E.parse_time(last[-1]["time"]) + 0.001)
        self.history.append({"time": ts, "rate": rate, "units": "mL/hr", "source": "as50"})
        if self.rec_t is None and rate > 0:           # first infusion of the case: TVI counts from here
            self.rec_t, self.rec_v = E.parse_time(ts), (self.tvi or 0.0)

    # ---------------------------------------------------------- TVI reconciliation
    def _reset_reconcile(self):
        self.rec_t, self.rec_v = None, 0.0            # last point where the model was set to TVI
        self.tvi_prev = self.tvi_prev_t = None        # TVI and time of the previous poll
        self.n_reconciled = 0

    def _add_delivered(self, t0, t1, ml):
        self.history.append({"from": E.format_time(t0), "to": E.format_time(t1), "delivered": round(ml, 4),
                             "units": "mL", "source": "as50-tvi"})
        self.n_reconciled += 1

    def _reconcile(self, now):
        """Called after every answered poll: when TVI has ticked since the previous poll, the model
        takes TVI as what went in up to the tick (the midpoint of the two polls)."""
        v = self.tvi
        if v is None:
            return
        prev, prev_t = self.tvi_prev, self.tvi_prev_t
        self.tvi_prev, self.tvi_prev_t = v, now
        if self.rec_t is None or prev is None or v == prev:
            return
        t_tick = max((prev_t + now) / 2.0, self.rec_t)
        if v < self.rec_v - 1e-9:                     # totaliser went back (cleared on the pump?)
            self.say(f"pump TVI went back from {self.rec_v:g} to {v:g} mL; model keeps its own count from here",
                     "warn")
            self.rec_t, self.rec_v = t_tick, v
            return
        if t_tick - self.rec_t < RECONCILE_MIN_S:
            return
        before = history_ml(self.history, t_tick)
        self._add_delivered(self.rec_t, t_tick, v - self.rec_v)
        self.rec_t, self.rec_v = t_tick, v
        self.jsonl.write(json.dumps({"t": local_time(now), "event": f"reconcile to TVI {v:g} mL "
                                     f"(model had {before:.3f} mL)", "level": "debug"}) + "\n")

    def _reconcile_close(self, now):
        """Close the open stretch at TVI now (pump stopped, e.g. before a concentration change)."""
        if self.rec_t is not None and self.tvi is not None and now > self.rec_t and self.tvi >= self.rec_v:
            self._add_delivered(self.rec_t, now, self.tvi - self.rec_v)
            self.rec_t, self.rec_v = now, self.tvi

    def _read_limits(self):
        self.maxrate = min(float(self.dev.query("MAXRATE")), self.a.max_rate)
        self.minrate = float(self.dev.query("MINRATE"))

    def setup_pump(self):
        d = self.dev
        try:
            self.say(f"pump: DEV={d.query('DEV')}")
        except AS50Error as e:
            self.say(f"pump: DEV? not answered ({e})", "warn")
        # Computer Control must be switched on while this program is already talking to the
        # pump: with the default TMR=60,1 the pump drops REMOTE after 60 s of silence
        # (bench finding 2026-12-03). So wait here, polling every second.
        t0 = time.monotonic()
        hint = -1e9
        while True:
            if self.quit:
                raise SystemExit("connection cancelled on the status screen")
            st = d.status()
            if "REMOTE" in st:
                break
            if time.monotonic() - hint > 10:
                hint = time.monotonic()
                self.say(f"waiting for Computer Control: on the pump press REMOTE CONTROL Y, then LOCK "
                         f"(STATUS flags {sorted(st)})")
            if time.monotonic() - t0 > self.a.remote_wait:
                raise SystemExit("REMOTE flag did not appear; power-cycle the pump and retry.")
            time.sleep(1.0)
        self.say(f"pump: STATUS flags {sorted(st)}")
        # After a power-cycle MODE?/MAXRATE? answer REJECT06 until MODE and SYRINGE are set
        # (bench 2026-12-03); the 35 mL test used MODE=1 then SYRINGE=T,60.
        try:
            mode = d.query("MODE").strip()
        except AS50Reject:
            mode = ""
        if mode != "1":
            try:
                d.command("MODE", "1")
            except AS50Reject as e:
                raise SystemExit(f"MODE=1 (mL/hr) refused ({e}); power-cycle the pump and retry.")
        try:
            syr = d.query("SYRINGE").strip()
        except AS50Reject:
            syr = ""
        if syr != self.cfg["syringe"]:
            try:
                d.command("SYRINGE", self.cfg["syringe"])
            except AS50Reject as e:
                raise SystemExit(f"SYRINGE={self.cfg['syringe']} refused ({e})")
        self.say(f"pump: MODE={d.query('MODE')} SYRINGE={d.query('SYRINGE')}")
        self._read_limits()
        self.say(f"pump: MAXRATE->{self.maxrate:g} mL/hr (cap {self.a.max_rate:g}), MINRATE {self.minrate:g}")
        try:
            d.command("STOP")
        except AS50Reject:
            pass                                   # REJECT06/07: already stopped
        self.tvi0 = self._read_tvi_raw()
        self.say(f"pump: TVI baseline {self.tvi0 if self.tvi0 is not None else '----'}")
        # what the pump kept from an earlier session (it keeps the program and totals while powered,
        # also across a reconnect): shown with a reset button (RESETMODE, Programmer's p.29)
        vals = self._pump_values()
        if (vals["tvi"] or 0) > 0 or (vals["rate"] or 0) > 0 or (vals["vtbi"] or 0) > 0:
            self.residual = vals
            self.say(f"pump: kept from before: TVI {self._v(vals['tvi'])} mL, rate {self._v(vals['rate'])} mL/hr, "
                     f"VTBI {self._v(vals['vtbi'])} mL (pump reset button clears them)")
        # TMR last, right before the control loop starts polling: at x10 in --sim the pump's
        # 10 s silence limit is 1 s of real time, and one dry run (2026-12-04) faulted with
        # COMMTIMEOUT when TMR was set earlier in the start-up.
        d.command("TMR", "10,2")
        self.say("pump: TMR=10,2 (pump stops itself after 10 s without messages)")

    @staticmethod
    def _num_or_none(txt):
        try:
            return float(str(txt).strip())
        except (TypeError, ValueError):
            return None                            # "---" / "----": not programmed / no total

    @staticmethod
    def _v(x):
        return "----" if x is None else f"{x:g}"

    def _pump_values(self):
        """TVI, PRIRATE and PRIVTBI as the pump holds them (queries: Programmer's p.27, TVI p.33)."""
        out = {}
        for k, q in (("tvi", "TVI"), ("rate", "PRIRATE"), ("vtbi", "PRIVTBI")):
            try:
                out[k] = self._num_or_none(self.dev.query(q))
            except AS50Reject:
                out[k] = None
        return out

    def pump_reset(self):
        """Clear what the pump kept (rate, VTBI, TVI total) with RESETMODE, then program it again as at
        start-up and begin a new case. RESETMODE is accepted in Standby only and discards all program
        parameters and totals (Programmer's p.29; REJECT16 while running, REJECT06 if no mode, p.38)."""
        if self.fault:
            return False, "FAULT 상태입니다. 원인 확인 후 F8로 해제한 뒤 초기화하세요"
        if self.bolus or (self.target not in (None, 0.0) and not self.paused):
            return False, "TCI 작동 중입니다. F7로 정지한 뒤 초기화하세요"
        d = self.dev
        if self.running or "RUNNING" in self.flags:
            self.stop_pump("pump reset")
        self._wait_stopped()
        if "RUNNING" in d.status():
            return False, "펌프가 아직 RUNNING입니다. 몇 초 뒤 다시 누르세요"
        before = self._pump_values()
        try:
            d.command("RESETMODE")
            how = "RESETMODE"
        except AS50Reject as e:
            if e.code != "06":                     # 06: no mode selected, nothing programmed yet
                return False, f"펌프가 RESETMODE를 거부했습니다 ({e})"
            how = "no mode selected"
        try:
            d.command("MODE", "1")
            d.command("SYRINGE", self.cfg["syringe"])
        except AS50Reject as e:
            raise Fault(f"after pump reset the pump refused MODE=1/SYRINGE={self.cfg['syringe']} ({e}); "
                        "check the mounted syringe, then restart the program")
        self._read_limits()
        after = self._pump_values()
        if (after["tvi"] or 0) > 0:                # totals should be gone; try the TOTAL clear as well
            try:
                d.command("CLRTVI")                # Programmer's p.22 (REJECT07 before any infusion, p.34)
            except AS50Reject:
                pass
            after = self._pump_values()
        d.command("TMR", "10,2")                   # keep the 10 s self-stop whatever RESETMODE did to it
        self.residual = None
        self.new_case()
        self.say(f"pump reset ({how}): TVI {self._v(before['tvi'])} -> {self._v(after['tvi'])} mL, "
                 f"rate {self._v(before['rate'])} -> {self._v(after['rate'])} mL/hr, "
                 f"VTBI {self._v(before['vtbi'])} -> {self._v(after['vtbi'])} mL; MODE=1 SYRINGE={self.cfg['syringe']} "
                 f"TMR=10,2 sent again; new case")
        left = (after["tvi"] or 0) > 0
        return (not left), (f"펌프 초기화: TVI {self._v(before['tvi'])} → {self._v(after['tvi'])} mL, 속도·VTBI 지움, 새 증례"
                            + (" (TVI가 남았습니다: 펌프에서 직접 지우세요)" if left else ""))

    def _read_tvi_raw(self):
        txt = self.dev.query("TVI").strip()
        if not txt or "-" in txt:
            return None
        return float(txt)

    def poll(self):
        """STATUS + TVI. Raises Fault on alarms."""
        try:
            flags = self.dev.status()
            tv = self._read_tvi_raw()
            self.comm_errors = 0
        except (AS50Timeout, AS50Error) as e:
            self.comm_errors += 1
            self.say(f"pump did not answer ({e}); {self.comm_errors}/3", "warn")
            self._open_comm_gap()
            if self.comm_errors >= 3:
                raise Fault("pump stopped answering (3 missed replies): fail-safe error on the pump? "
                            "(see its display, e.g. ERROR M016015); it stops itself after 10 s (TMR)")
            return
        now = self.clock.now()
        self.last_ok_t = now
        self.flags = flags
        if tv is not None:
            self.tvi = tv - (self.tvi0 or 0.0)
        if self.comm_gap_t is not None:
            gap = now - self.comm_gap_t
            if self.running and "RUNNING" in flags:
                dv = None if (self.tvi is None or self.comm_gap_tvi is None) else self.tvi - self.comm_gap_tvi
                r_gap = dv / gap * 3600.0 if (dv is not None and gap > 1.0) else self.cmd_rate
                for h in reversed(self.history):
                    if h.get("source") == "as50-noreply":
                        h["rate"], h["source"] = round(max(0.0, r_gap), 3), "as50-gap-tvi"
                        break
                self._record_rate(self.cmd_rate, now)
                self.say(f"pump answered again after {gap:.0f} s and is RUNNING; model uses "
                         f"{r_gap:.1f} mL/h for the gap (TVI +{dv if dv is not None else float('nan'):.2f} mL)")
            self.comm_gap_t = self.comm_gap_tvi = None
        self._reconcile(now)
        alarms = sorted(flags & set(ALARM_FLAGS))
        if alarms:
            raise Fault(f"pump alarm: {', '.join(alarms)}")
        if "REMOTE" not in flags:
            raise Fault("pump left Computer Control mode (REMOTE flag gone)")
        pump_running = "RUNNING" in flags
        m = self.clock.mono()
        if self.running and not pump_running and self.start_at is not None and m - self.start_at < START_SETTLE_S:
            pump_running = True                           # RUNNING not shown yet just after PRIST
        if pump_running and not self.running and self.stop_at is not None:
            since = m - self.stop_at
            if since < STOP_SETTLE_S:                     # stale RUNNING bit just after STOP
                if since >= STOP_RESEND_S and not self.stop_resent:
                    self.stop_resent = True
                    try:
                        self.dev.command("STOP")
                        note = "ACK"
                    except AS50Reject as e:
                        note = f"REJECT{e.code}"
                    self.say(f"pump still shows RUNNING {since:.1f} s after STOP; STOP sent again ({note})")
                pump_running = False
            else:
                raise Fault(f"pump still running {since:.1f} s after STOP")
        elif not pump_running and not self.running and self.stop_at is not None:
            lag = m - self.stop_at
            if lag > 1.0:
                self.say(f"pump: RUNNING cleared {lag:.1f} s after STOP")
            self.stop_at = None
        if self.running and not pump_running:
            self._record_rate(0.0, self.clock.now())
            self.running = False
            self.cmd_rate = 0.0
            self.standby_since = self.clock.mono()
            why = "VTBI (volume cap) reached" if flags & {"COMPLETE", "VOLUME"} else "unexpected stop"
            raise Fault(f"pump stopped by itself: {why}; flags {sorted(flags)}")
        if pump_running and not self.running:
            raise Fault("pump is running but the controller did not start it")
        vol = max(self.tvi or 0.0, self.model_ml())
        if vol >= self.max_volume - 0.05:
            raise Fault(f"volume cap {self.max_volume:g} mL reached (TVI {self.tvi}, model {self.model_ml():.2f})")
        self._quiet_idle(flags)

    def _quiet_idle(self, flags):
        """Keep the PUMP IS IDLE tone off while the controller holds the pump stopped on purpose.

        The AS50 raises PUMP IS IDLE 15 s after an infusion stops without a keypress, and after
        2 min in Standby (Operator's Manual 07-19-B3-430 pp.19, 78, 81; STATUS bit IDLE,
        Programmer's Manual App. B p.B-1). TCI stops the pump on purpose: before F5, in
        waitingForPeak, on F6/F7. SILENCE mutes the tone for 2 min, each SILENCE restarts the
        2 min, and an alarm that starts later sounds again (Programmer's Manual p.30).

        Sent only when all of these hold, so no other tone is ever muted:
          IDLE set, REMOTE set, the pump in Standby (no RUNNING, not started by us, no bolus),
          no FAULT latched (then the idle tone is left as an extra reminder), and no other
          tone condition in STATUS (as50.TONE_FLAGS: occlusion, empty, syringe, battery,
          volume limit, COMM TIMEOUT/FAULT, ...).
        The IDLE bit is reset only by a keypress (App. B), so it can stay set from an earlier
        Standby; SILENCE therefore also goes out just after each moment the pump would raise
        IDLE again (16 s, 121 s, then every 2 min after the stop), and every 30 s.
        """
        quiet = (self.a.idle_silence and "IDLE" in flags and "REMOTE" in flags
                 and "RUNNING" not in flags and not self.running and not self.bolus
                 and not self.fault and not (flags & set(TONE_FLAGS)))
        if not quiet:
            self.idle_silenced_at = None
            self.idle_quiet = False
            return
        m = self.clock.mono()
        last = self.idle_silenced_at
        due = last is None or m - last >= IDLE_SILENCE_EVERY
        if not due and self.standby_since is not None:
            rel_now, rel_last = m - self.standby_since, last - self.standby_since
            kick = None                                   # latest "pump re-raises IDLE" moment + 1 s
            for t in IDLE_TRIGGERS_S:
                if t + 1.0 <= rel_now:
                    kick = t + 1.0
            if rel_now >= IDLE_TRIGGERS_S[-1] + 1.0:
                k = math.floor((rel_now - IDLE_TRIGGERS_S[-1] - 1.0) / IDLE_REPEAT_S)
                kick = IDLE_TRIGGERS_S[-1] + 1.0 + k * IDLE_REPEAT_S
            due = kick is not None and kick > rel_last
        if not due:
            return
        try:
            self.dev.command("SILENCE")
        except AS50Error as e:                            # REJECT, timeout: never a FAULT by itself
            self.silence_failed += 1
            if self.silence_failed == 1:
                self.say(f"SILENCE for PUMP IS IDLE failed ({e}); the idle tone may sound "
                         "(warned once; later failures go to the .jsonl log)", "warn")
            else:
                self.jsonl.write(json.dumps({"t": local_time(self.clock.now()),
                                             "event": f"SILENCE failed ({e})", "level": "debug"}) + "\n")
            self.idle_silenced_at = m                     # retry after the usual interval
            return
        self.n_silence += 1
        if last is None:
            self.say("pump: PUMP IS IDLE while stopped on purpose -> SILENCE (repeated while stopped; "
                     "other alarms still sound)")
        self.idle_silenced_at = m
        self.idle_quiet = True

    def model_ml(self, t=None):
        """mL in the model since the case started: pump TVI up to its last tick, commanded rates after."""
        t = self.clock.now() if t is None else t
        return history_ml(self._history_view(t), t)

    def commanded_ml(self, t=None):
        """mL the commanded rates alone would have given (no TVI correction), for comparison."""
        t = self.clock.now() if t is None else t
        return history_ml([h for h in self._history_view(t) if "delivered" not in h], t)

    def stop_pump(self, why):
        note = ""
        try:
            self.dev.command("STOP")
            t = self._ack_time()
            self.stop_at, self.stop_resent = self.clock.mono(), False
        except AS50Reject as e:
            t = self._ack_time()                   # REJECT06/07: already stopped; REJECT00: not in remote
            note = f", pump answered REJECT{e.code}"
        if self.running or self.cmd_rate != 0:
            self._record_rate(0.0, t)
        if self.running or self.standby_since is None:
            self.standby_since = self.clock.mono()        # the pump's PUMP IS IDLE clock starts here
        self.running = False
        self.cmd_rate = 0.0
        self.say(f"pump STOP ({why}{note})")

    def _wait_stopped(self):
        """Before PRIRATE/PRIST shortly after a STOP, wait until STATUS drops RUNNING (2-4 s on the
        bench, see STOP_SETTLE_S). Each STATUS query is a message, so TMR=10,2 stays satisfied."""
        if self.stop_at is None:
            return
        while self.clock.mono() - self.stop_at < STOP_SETTLE_S:
            if "RUNNING" not in self.dev.status():
                lag = self.clock.mono() - self.stop_at
                if lag > 1.0:
                    self.say(f"pump: RUNNING cleared {lag:.1f} s after STOP (waited before restart)")
                self.stop_at = None
                return
            self.clock.sleep(0.3)
        raise Fault(f"pump still shows RUNNING {STOP_SETTLE_S:g} s after STOP; not restarting")

    def apply_rate(self, r, why):
        """Run the pump at r mL/hr (r already on the AS50 grid and >= MINRATE, or 0)."""
        if r <= 0:
            if self.running:
                self.stop_pump(why)
            elif self.cmd_rate != 0:
                self._record_rate(0.0, self.clock.now())
                self.cmd_rate = 0.0
            return
        if r == self.cmd_rate and self.running:
            return
        txt = fmt_rate(r)
        d = self.dev
        if self.running and self.rate_change_needs_stop:
            self.stop_pump("rate change needs a stop")
        if self.running:
            try:
                d.command("PRIRATE", txt)
                t = self._ack_time()
            except AS50Reject as e:
                self.say(f"PRIRATE while running refused ({e}); from now on STOP/PRIRATE/PRIST", "warn")
                self.rate_change_needs_stop = True
                self.stop_pump("rate change needs a stop")
                return self.apply_rate(r, why)
        else:
            self._wait_stopped()
            d.command("PRIRATE", txt)
            remaining = self.max_volume - max(self.tvi or 0.0, self.model_ml())
            vtbi = int(math.floor(remaining))
            if vtbi < 1:
                raise Fault(f"volume cap: {remaining:.2f} mL left")
            try:
                d.command("PRIVTBI", str(vtbi))
            except AS50Reject as e:
                self.say(f"PRIVTBI={vtbi} refused ({e}); software volume cap still active", "warn")
            d.command("PRIST")
            t = self._ack_time()
            self.start_at, self.stop_at = self.clock.mono(), None
            self.running = True
        got = float(d.query("PRIRATE"))
        if abs(got - r) > 1e-6:
            raise Fault(f"pump runs {got} mL/hr but {r} was commanded")
        self._record_rate(r, t)
        self.cmd_rate = r
        self.say(f"rate {r:g} mL/hr ({why})")

    # ---------------------------------------------------------- backend
    def build_request(self, now_txt):
        self.n_req += 1
        pump = {"rateUnits": "mL/hr", "maxRate": self.maxrate, "minRate": self.minrate,
                "rateResolution": 0.01, "currentRate": self.cmd_rate, "state": "running"}
        if self.tvi is not None:
            pump["volumeInfused"] = {"value": round(self.tvi, 3), "units": "mL"}
        if self.syringe_ml:
            left = self.syringe_ml - ((self.tvi or 0.0) - self.syringe_tvi0)
            pump["syringeVolumeRemaining"] = {"value": round(max(0.0, left), 3), "units": "mL"}
        pt = self.pt
        return {"requestId": f"as50-{self.session}-p{self.index}-{self.n_req:06d}", "drug": self.drug,
                "now": now_txt,
                "patient": {"weight": pt["weight"], "height": pt["height"], "age": pt["age"], "sex": pt["sex"]},
                "infusate": self.infusate, "pump": pump,
                "target": {"site": self.site, "value": self.target, "units": self.tunits},
                "timing": {"latency": self.a.latency, "interval": self.a.interval},
                "history": list(self.history)}

    def call_backend(self, req, timeout):
        if self.a.backend == "local":
            return E.compute(req, self.K, received_at=self.clock.now())
        url = f"{self.a.server.rstrip('/')}/tci/v1/drugs/{self.drug}/rate"
        body = json.dumps(req).encode()
        r = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            if resp.status != 200:
                raise AS50Error(f"HTTP {resp.status}")
            out = json.loads(resp.read().decode())
        try:
            sh = E.compute(req, self.K, received_at=self.clock.now())
            self.shadow_diff = abs(sh["rate"]["value"] - out["rate"]["value"])
            if self.shadow_diff > 0.011:
                self.say(f"shadow: local port {sh['rate']['value']} vs stanpumpR {out['rate']['value']} mL/hr", "warn")
        except Exception as e:  # noqa: BLE001 - shadow is informational
            self.say(f"shadow computation failed: {e}", "warn")
        return out

    def cpmax_rate(self, now):
        """Highest rate (mL/hr) that keeps the model Cp at or below Cp_max at the end of the next
        interval (Shafer-Gregg plasma step, tci_engine.tci_rate). Approximate: ignores latency."""
        H = E.build_history(self.history, now, self.mass, self.pt["weight"], self.infusate, [])
        S = E.states_from_history(H, self.K)
        base_min, _ = E.tci_rate(S["p"], S["e"], self.cp_max, "plasma", self.a.interval / 60, self.K)
        factor = E.unit_factor("mL/hr", self.mass, self.pt["weight"], H["concBase"])
        return base_min / factor

    def cycle(self):
        now = self.clock.now()
        now_txt = E.format_time(now)
        req = self.build_request(now_txt)
        self.last_req_sent = self.clock.mono()
        timeout = 5.0 if self.hold_until is None else max(1.0, min(5.0, (self.hold_until - now)))
        try:
            resp = self.call_backend(req, timeout)
        except urllib.error.HTTPError as e:
            self.say(f"backend HTTP {e.code}: {e.read()[:300]!r} -> no response", "warn")
            self.next_req = self.clock.mono() + 1.0
            return
        except E.TciError as e:
            self.say(f"controller refused: {e} -> no response", "warn")
            self.next_req = self.clock.mono() + 1.0
            return
        except Exception as e:  # noqa: BLE001 - any failure is "no response" (rule 5)
            self.say(f"backend failed: {e!r} -> no response", "warn")
            self.next_req = self.clock.mono() + 1.0
            return
        arrival = self.clock.now()
        problems = []
        if resp.get("apiVersion") != "1.0":
            problems.append("apiVersion")
        if resp.get("requestId") != req["requestId"]:
            problems.append("requestId")
        if resp.get("drug") != self.drug:
            problems.append("drug")
        tg = resp.get("target", {})
        if tg.get("value") != self.target or tg.get("units") != self.tunits or tg.get("site") != self.site:
            problems.append("target")
        if resp.get("rate", {}).get("units") != "mL/hr":
            problems.append("rate.units")
        if resp.get("timing", {}).get("now") != now_txt:
            problems.append("timing.now")
        if problems:
            self.say(f"response discarded: mismatch {problems}", "warn")
            self.next_req = self.clock.mono() + 1.0
            return
        hold_abs = E.parse_time(resp["timing"]["holdUntil"])
        if arrival > hold_abs:
            self.say("response arrived after holdUntil -> discarded", "warn")
            self.next_req = self.clock.mono() + 1.0
            return
        r = as50_floor(resp["rate"]["value"])
        why = f"{resp['controller']['phase']}, ideal {resp['rate']['ideal']:.2f}"
        # Local Cp_max ceiling: only ever lowers the commanded rate; the next request carries
        # the lower rate in its history, so the engine plans from what was actually given.
        self.cpmax_limited = False
        if self.cp_max and r > 0:
            cap = self.cpmax_rate(now)
            if r > cap:
                r = as50_floor(max(0.0, cap))
                self.cpmax_limited = True
                why += f", Cp_max {self.cp_max:g} limits to {cap:.2f}"
        if 0 < r < self.minrate:
            r = 0.0
        self.apply_rate(r, why)
        m_arr = self.clock.mono()
        self.hold_until = m_arr + resp["segment"]["holdSeconds"]
        fb = as50_floor(resp["fallback"]["rate"])
        if self.cpmax_limited:
            fb = min(fb, r)
        self.fallback = (0.0 if fb < self.minrate else fb, resp["fallback"]["maxSeconds"])
        self.fallback_until = None
        nxt_abs = E.parse_time(resp["timing"]["nextRequestAt"])
        self.next_req = max(self.last_req_sent + 1.0,
                            min(m_arr + (nxt_abs - arrival), self.last_req_sent + self.a.interval))
        codes = [w["code"] for w in resp.get("warnings", [])]
        if codes and codes != [w["code"] for w in (self.last_resp or {}).get("warnings", [])]:
            self.say(f"API warnings: {codes}", "warn")
        with self.lock:
            self.last_resp = resp
            self.warnings = resp.get("warnings", [])
        slim = {k: v for k, v in req.items() if k != "history"}
        slim["historyLength"] = len(req["history"])
        self.jsonl.write(json.dumps({"t": local_time(now), "request": slim, "response": {
            k: resp.get(k) for k in ("rate", "segment", "fallback", "timing", "controller", "state", "prediction",
                                     "delivered", "warnings")}, "commanded": r,
            "cpMaxLimited": self.cpmax_limited}) + "\n")
        self.jsonl.flush()

    # ---------------------------------------------------------- state
    def state(self):
        if self.fault:
            return "fault"
        if self.bolus:
            return "bolus"
        if self.target is None:
            return "idle"
        if self.paused:
            return "pause"
        if self.target == 0:
            return "stop"
        return "run"

    def _clear_control(self):
        self.hold_until = self.fallback = self.fallback_until = None
        self.next_req = None

    def new_case(self):
        try:
            self.csvf.close()
            self.jsonl.close()
        except Exception:  # noqa: BLE001
            pass
        self.session = time.strftime("%Y%m%d_%H%M%S")
        self._open_logs()
        now = self.clock.now()
        self.t_start = now
        self.t_first = None
        self.history = [{"time": E.format_time(now), "infusate": self.infusate, "source": "as50"}]
        raw = self._read_tvi_raw()
        self.tvi0 = raw
        self.tvi = None
        self.syringe_tvi0 = 0.0
        self._reset_reconcile()
        self.target = None
        self.paused = False
        self.bolus = None
        self.last_resp = None
        self.warnings = []
        self._clear_control()
        with self.lock:
            self.series = []
            self.events = []
        self.say(f"new case: history cleared, TVI baseline {raw if raw is not None else '----'}, "
                 f"logs {os.path.basename(self.log_path)}")

    # ---------------------------------------------------------- commands
    def request(self, *cmd, timeout=5.0):
        """From another thread: queue a command and wait for its (ok, message)."""
        if not self.ready:
            return False, "펌프 준비 중 (REMOTE CONTROL Y + LOCK 대기)"
        box = {"ev": threading.Event()}
        self.cmdq.put(cmd + (box,))
        if not box["ev"].wait(timeout):
            return False, "응답 없음 (제어 루프 지연)"
        return box["ok"], box["msg"]

    def _open_comm_gap(self):
        """The pump did not answer: a fail-safe stops the motor and silences the pump (Programmer's
        p.19), so count no infusion from its last answer; the volume goes back if it answers RUNNING."""
        if self.running and self.comm_gap_t is None and self.last_ok_t is not None:
            self.comm_gap_t, self.comm_gap_tvi = self.last_ok_t, self.tvi
            self._record_rate(0.0, self.last_ok_t)
            self.history[-1]["source"] = "as50-noreply"
            self.say(f"model: no infusion counted from the pump's last answer at "
                     f"{local_time(self.last_ok_t)[11:19]} until it answers again", "warn")

    def _comm_fault_reason(self, e):
        """A refused or failed message often means the pump has just alarmed (an occlusion makes it
        leave Computer Control, so the next PRIRATE is refused): name the alarm when STATUS shows one.
        No answer at all (after the driver's retries) is treated like missed polls: fail-safe."""
        if isinstance(e, AS50Timeout):
            self._open_comm_gap()
            return (f"pump stopped answering ({e}): fail-safe error on the pump? (see its display, "
                    "e.g. ERROR M016015); it stops itself after 10 s (TMR)")
        try:
            flags = self.dev.status()
        except Exception:  # noqa: BLE001
            return f"pump communication error: {e}"
        alarms = sorted(flags & set(ALARM_FLAGS))
        if alarms:
            return f"pump alarm: {', '.join(alarms)} (pump refused: {e})"
        if "REMOTE" not in flags:
            return f"pump left Computer Control mode (REMOTE flag gone; pump refused: {e})"
        return f"pump communication error: {e}"

    def _dispatch(self, cmd):
        box = cmd[-1] if cmd and isinstance(cmd[-1], dict) and "ev" in cmd[-1] else None
        if box is not None:
            cmd = cmd[:-1]
        try:
            res = self.handle(cmd)
        except (AS50Timeout, AS50Error) as e:
            self.latch(self._comm_fault_reason(e))
            res = (False, f"펌프 통신 오류: {e}")
        except Fault as f:
            self.latch(str(f))
            res = (False, str(f))
        ok, msg = res if isinstance(res, tuple) else (True, "")
        if box is not None:
            box["ok"], box["msg"] = ok, msg
            box["ev"].set()

    def _set_target(self, value, site):
        if self.fault:
            msg = f"target ignored: FAULT latched ({self.fault}); reset (F8) first"
            self.say(msg, "warn")
            return False, "FAULT 상태입니다. 원인 확인 후 F8로 해제하세요"
        if not (0 <= value <= 5 * self.upper):
            self.say(f"target {value} refused (0 to {5 * self.upper:g} {self.tunits})", "warn")
            return False, f"목표는 0–{5 * self.upper:g} {self.tunits}"
        peak = (self.last_resp or {}).get("prediction", {}).get("peakCe")
        old = self.target
        self.site = site
        self.cfg["site"] = site
        if value > 0:
            self.cfg["target"] = value
        self.target = value
        if self.t_first is None and value > 0:
            self.t_first = self.clock.now()
        self.say(f"target {old} -> {value} {self.tunits} ({site})" + (" [paused]" if self.paused else ""))
        if value == 0 or (peak is not None and value < peak and old is not None and value < old):
            self.apply_rate(0.0, "target lowered below predicted peak (rule 6)")
        self.event = True
        return True, f"목표 {value:g} {self.tunits} ({site})"

    def handle(self, cmd):
        kind = cmd[0]
        if kind == "target":
            value, site = cmd[1], cmd[2] or self.site
            return self._set_target(value, site)
        if kind == "preset":                      # target for F5, set while idle
            value, site = cmd[1], cmd[2] or self.site
            if not (0 < value <= 5 * self.upper):
                return False, f"목표는 0–{5 * self.upper:g} {self.tunits}"
            self.cfg["target"], self.cfg["site"], self.site = value, site, site
            self.say(f"preset target {value} {self.tunits} ({site}); F5 starts")
            return True, f"목표 {value:g} {self.tunits} ({site}) 준비, F5로 시작"
        if kind == "start":
            if self.fault:
                return False, "FAULT 상태입니다. F8로 해제한 뒤 시작하세요"
            if self.bolus:
                return False, "볼루스 중입니다"
            if self.paused:
                self.paused = False
                self.event = True
                self.say("resume (F5)")
                return True, "재개"
            if self.target:
                return False, "이미 작동 중"
            v = self.cfg.get("target")
            if not v:
                return False, "목표가 없습니다. Ctrl+E/Ctrl+P 또는 F2에서 정하세요"
            self.say("start (F5)")
            return self._set_target(v, self.cfg["site"])
        if kind == "pause":
            if self.target is None or self.fault:
                return False, "일시정지할 주입이 없습니다"
            if self.paused:
                return False, "이미 일시정지"
            self.paused = True
            self.bolus = None
            self._clear_control()
            self.apply_rate(0.0, "pause (F6)")
            self.say("paused (F6): model keeps running, F5 resumes")
            return True, "일시정지 (F5로 재개)"
        if kind == "stop":
            self.bolus = None
            self.paused = False
            self.target = 0.0 if self.target is not None else None
            self.apply_rate(0.0, "stop command")
            self.event = self.target is not None
            return True, "정지 (목표 0)"
        if kind == "reset":
            if self.fault:
                if "RUNNING" in self.flags:
                    self.say("reset refused: pump still running", "warn")
                    return False, "펌프가 아직 돌고 있습니다"
                self.say(f"fault cleared ({self.fault}); target is 0 until you set one")
                self.fault = None
                self.target = 0.0
                self.paused = False
                self._clear_control()
                self.event = True
                return True, "FAULT 해제. 목표 0, 다시 시작하려면 Ctrl+E/F5"
            if self.running or "RUNNING" in self.flags or self.bolus:
                return False, "작동 중에는 새 증례로 초기화할 수 없습니다. F7 정지 후 F8"
            if self.target not in (None, 0.0) and not self.paused:
                return False, "F7로 정지한 뒤 F8을 누르세요"
            self.new_case()
            return True, "새 증례 시작 (기록 초기화)"
        if kind == "bolus":
            dose = cmd[1]
            if self.fault:
                return False, "FAULT 상태입니다"
            if self.bolus:
                return False, "볼루스가 이미 진행 중"
            if not (dose > 0):
                return False, "볼루스 용량은 0보다 커야 합니다"
            vol = dose / self.infusate["concentration"]
            remaining = self.max_volume - max(self.tvi or 0.0, self.model_ml())
            if vol > remaining - 0.05:
                return False, f"볼루스 {vol:.2f} mL가 남은 부피 상한 {remaining:.2f} mL를 넘습니다"
            rate = as50_floor(self.maxrate)
            dur = vol / rate * 3600.0
            self._clear_control()
            self.apply_rate(rate, f"bolus {dose:g} {self.mass} = {vol:.2f} mL over {dur:.1f} s")
            self.bolus = {"end": self.clock.mono() + dur, "dose": dose, "vol": vol, "dur": dur}
            if self.t_first is None:
                self.t_first = self.clock.now()
            self._event_log({"type": "Bolus", "drug": self.drug, "amount": dose, "unit": self.mass,
                             "text": f"{vol:.2f} mL at {rate:g} mL/h"})
            return True, f"볼루스 {dose:g} {self.mass} ({vol:.2f} mL, {dur:.0f} s)"
        if kind == "cpmax":
            v = cmd[1]
            if v is not None and not (v > 0):
                return False, "Cp_max는 0보다 커야 합니다 (끄려면 빈칸)"
            self.cp_max = v
            self.cfg["cpMax"] = v
            self.say(f"Cp_max {'off' if v is None else f'{v:g} ' + self.tunits}")
            self.event = self.target is not None
            return True, "Cp_max 해제" if v is None else f"Cp_max {v:g} {self.tunits}"
        if kind == "ceawake":
            v = cmd[1]
            if not (v >= 0):
                return False, "Ce_awake는 0 이상"
            self.ce_awake = v
            self.cfg["ceAwake"] = v
            self.say(f"Ce_awake {v:g} {self.tunits}")
            return True, f"Ce_awake {v:g} {self.tunits}"
        if kind == "config":
            return self.apply_config(cmd[1], cmd[2])
        if kind == "syringe":
            return self.switch_syringe(cmd[1], cmd[2], cmd[3])
        if kind == "event":
            self._event_log(cmd[1])
            return True, "기록함"
        if kind == "pumpreset":
            return self.pump_reset()
        if kind == "quit":
            self.quit = True
            return True, ""
        if kind == "detail":
            print(json.dumps(self.snapshot(full=False), indent=1)[:4000], flush=True)
            return True, ""
        return False, f"unknown command {kind}"

    def _event_log(self, ev):
        t = self.clock.now()
        rec = {"t": local_time(t), "elapsed": (t - self.t_start) if self.t_start else 0.0}
        rec.update({k: ev.get(k) for k in EVENT_FIELDS if ev.get(k) not in (None, "")})
        try:
            S, H = self.model_state(t)
            rec.update(cp=round(sum(S["p"]), 4), ce=round(sum(S["e"]), 4), target=self.target, site=self.site)
            pd = self.pd_predict(H)
            if pd:
                rec["bis_pred"] = round(pd["bis"], 1)
        except Exception:  # noqa: BLE001 - a record is still worth keeping without the model values
            pass
        with self.lock:
            self.events.append(rec)
        parts = [str(rec.get(k)) for k in ("type", "sign", "drug", "amount", "unit", "text") if rec.get(k) is not None]
        if rec.get("bis") is not None:
            parts.append(f"BIS {rec['bis']:g}")
        if rec.get("bis_pred") is not None:
            parts.append(f"(predicted {rec['bis_pred']:g})")
        self.say("EVENT " + " ".join(parts))
        self.jsonl.write(json.dumps({"t": rec["t"], "record": rec}) + "\n")
        self.jsonl.flush()

    def apply_config(self, cfg, K):
        if self.running or self.state() in ("run", "bolus"):
            return False, "TCI 작동 중에는 설정을 바꿀 수 없습니다. F6 일시정지 또는 F7 정지 후 F2"
        old = self.cfg
        delivered = self._delivered_any()
        if delivered and cfg["drug"] != old["drug"]:
            return False, "이미 투여한 기록이 있어 약물을 바꿀 수 없습니다. F8로 새 증례를 시작하세요"
        conc_changed = abs(cfg["conc"] - old["conc"]) > 1e-12 or cfg["drug"] != old["drug"]
        if cfg["syringe"] != old["syringe"]:
            try:
                self.dev.command("SYRINGE", cfg["syringe"])
            except AS50Reject as e:
                return False, f"펌프가 SYRINGE={cfg['syringe']}를 거부 ({e}); 장착한 주사기와 맞는지 확인"
            self._read_limits()
            self.say(f"pump: SYRINGE={cfg['syringe']} MAXRATE->{self.maxrate:g} MINRATE {self.minrate:g}")
        if cfg["volPresent"] != old.get("volPresent"):
            self.syringe_tvi0 = self.tvi or 0.0
        self.cfg = dict(cfg)                       # cfg target is the F5 preset; Ctrl+E/P change a live one
        self._derive(K)
        if conc_changed:
            self._reconcile_close(self.clock.now())
            if delivered:
                self.history.append({"time": self._next_ts(), "infusate": self.infusate, "source": "as50"})
            else:
                self.history = [h for h in self.history if "infusate" not in h]
                self.history.insert(0, {"time": E.format_time(self.t_start or self.clock.now()),
                                        "infusate": self.infusate, "source": "as50"})
        if self.target is not None and not self.paused:
            self.event = True
        self.say(f"config: {self.K['label']}; {DRUG_NAMES[self.drug]} {cfg['conc']:g} {self.mass}/mL; "
                 f"patient {self.pt['weight']:g} kg {self.pt['height']:g} cm {self.pt['age']:g} y {self.pt['sex']}; "
                 f"site {self.site}; cap {self.max_volume:g} mL")
        self.say_pd()
        self.jsonl.write(json.dumps({"t": local_time(self.clock.now()), "config": self.cfg,
                                     "model": model_summary(self.K), "pd": PD.summary(self.PD)}) + "\n")
        self.jsonl.flush()
        return True, "설정 적용"

    def _next_ts(self):
        t = self.clock.now()
        last = [h for h in self.history if "time" in h]
        if last and E.parse_time(last[-1]["time"]) >= t:
            t = E.parse_time(last[-1]["time"]) + 0.001
        return E.format_time(t)

    def switch_syringe(self, code, conc, vol_present):
        if self.running or self.state() in ("run", "bolus"):
            return False, "주사기 교체는 TCI를 멈춘 뒤에 합니다 (F6 일시정지 또는 F7 정지)"
        cfg = dict(self.cfg)
        cfg["syringe"], cfg["conc"], cfg["volPresent"] = code, conc, vol_present
        try:
            cfg = normalize_config(cfg, self.hard_max_volume, self.a.backend)
        except ConfigError as e:
            return False, str(e)
        ok, msg = self.apply_config(cfg, self.K)
        if ok:
            self.syringe_tvi0 = self.tvi or 0.0
            self._event_log({"type": "Syringe", "text": f"{code} {conc:g} {self.mass}/mL"
                             + (f" {vol_present:g} mL" if vol_present else "")})
            return True, "주사기 교체 반영" + (" (F5로 재개)" if self.paused else "")
        return ok, msg

    def latch(self, reason):
        if self.fault:
            return
        self.say(f"FAULT: {reason}", "fault")
        self.bolus = None
        try:
            self.stop_pump("fault")
        except Exception as e:  # noqa: BLE001
            self.say(f"STOP after fault failed: {e!r} - pump stops itself within 10 s (TMR)", "fault")
            if (self.running or self.cmd_rate != 0) and self.comm_gap_t is None:
                # no answer to STOP either: count no infusion from the pump's last answer
                self._record_rate(0.0, self.last_ok_t or self.clock.now())
                self.history[-1]["source"] = "as50-noreply"
            self.running = False
            self.cmd_rate = 0.0
        self.comm_gap_t = self.comm_gap_tvi = None
        self.fault = reason
        self._clear_control()
        print("\a", end="", flush=True)

    # ---------------------------------------------------------- snapshot
    def model_state(self, t):
        H = E.build_history(self._history_view(t), t, self.mass, self.pt["weight"], self.infusate, [])
        return E.states_from_history(H, self.K), H

    def say_pd(self):
        if self.PD:
            self.say(f"PD (표시 전용): {self.PD['label']}; BIS ke0 {self.PD['ke0']:.3f}/min, Ce50 {self.PD['ce50']:.3g}, "
                     f"delay {self.PD['lagS']:.0f} s")

    def pd_predict(self, H):
        """Predicted BIS for the delivered history (tci_pd), or None. Never raises: this is a
        display value and must not disturb the control loop or a record."""
        if not self.PD:
            return None
        try:
            r = PD.predict(self.PD, H)
            return r if math.isfinite(r["bis"]) else None
        except Exception:  # noqa: BLE001
            return None

    def snapshot(self, full=True):
        t = self.clock.now()
        if self.t_start is None:
            return {"index": self.index, "name": self.name, "ready": False, "port": self.port_label,
                    "setupError": self.setup_error,
                    "cfg": self.cfg, "model": model_summary(self.K), "pd": PD.summary(self.PD),
                    "drug": self.drug, "units": self.tunits,
                    "massUnits": self.mass, "state": "connecting", "log": list(self.logbuf[-60:])}
        S, H = self.model_state(t)
        lr = self.last_resp or {}
        cp, ce = sum(S["p"]), sum(S["e"])
        pdv = self.pd_predict(H)
        model_ml = self.model_ml(t)
        dose = H["delivered"]                                  # base mass (mg or mcg)
        w = self.pt["weight"]
        conc = self.infusate["concentration"]
        if self.tunits == "ng/mL":
            inf_rate, inf_units = self.cmd_rate * conc / 60.0 / w, "mcg/kg/min"
        else:
            inf_rate, inf_units = self.cmd_rate * conc / w, f"{self.mass}/kg/h"
        wake_site = "effect" if self.K["ke0"] > 0 else "plasma"
        try:
            wsec, beyond = E.decrement(S, self.K, wake_site, self.ce_awake)
            wake = None if beyond or wsec is None else wsec / 60.0
        except Exception:  # noqa: BLE001
            wake = None
        dec = []                                   # time for C at the TCI site to fall by 50/70/80 % if stopped now
        c0 = sum(S["e"]) if wake_site == "effect" else sum(S["p"])
        for pct in DECREMENT_PCTS:
            try:
                if c0 <= 1e-9:
                    dec.append(None)
                    continue
                dsec, beyond = E.decrement(S, self.K, wake_site, c0 * (1 - pct / 100.0))
                dec.append(-1 if beyond or dsec is None else dsec / 60.0)
            except Exception:  # noqa: BLE001
                dec.append(None)
        vol = max(self.tvi or 0.0, model_ml)
        left = self.max_volume - vol
        to_cap = left / self.cmd_rate * 60.0 if self.cmd_rate > 0 else None
        syr_left = None
        if self.syringe_ml:
            syr_left = self.syringe_ml - ((self.tvi or 0.0) - self.syringe_tvi0)
        snap = {
            "index": self.index, "name": self.name, "ready": self.ready, "port": self.port_label,
            "time": E.format_time(t), "session": self.session, "state": self.state(),
            "elapsed": t - self.t_start, "sinceStart": (t - self.t_first) if self.t_first else 0.0,
            "cfg": self.cfg, "model": model_summary(self.K),
            "pd": PD.summary(self.PD),
            "bisPred": None if not pdv else pdv["bis"], "cePd": None if not pdv else pdv["ce"],
            "caMet": None if not pdv else pdv["ca"],
            "drug": self.drug, "drugName": DRUG_NAMES[self.drug], "units": self.tunits, "massUnits": self.mass,
            "patient": self.pt, "infusate": self.infusate, "target": self.target, "site": self.site,
            "presetTarget": self.cfg.get("target"), "upper": self.upper, "fault": self.fault,
            "paused": self.paused,
            "bolus": None if not self.bolus else {"dose": self.bolus["dose"], "vol": self.bolus["vol"],
                                                  "left": max(0.0, self.bolus["end"] - self.clock.mono())},
            "pump": {"flags": sorted(self.flags), "idleQuiet": self.idle_quiet, "nSilence": self.n_silence,
                     "running": self.running, "rate": self.cmd_rate, "tvi": self.tvi,
                     "maxRate": self.maxrate, "minRate": self.minrate, "maxVolume": self.max_volume,
                     "hardMaxVolume": self.hard_max_volume, "syringe": self.cfg["syringe"]},
            "cp": cp, "ce": ce, "modelMl": model_ml, "cmdMl": self.commanded_ml(t), "dose": dose, "infRate": inf_rate, "infRateUnits": inf_units,
            "ceAwake": self.ce_awake, "wakeMin": wake,
            "decrement": {"site": wake_site, "pct": list(DECREMENT_PCTS), "min": dec}, "residual": self.residual, "cpMax": self.cp_max, "cpMaxLimited": self.cpmax_limited,
            "volLeft": left, "minToCap": to_cap,
            "syringeLeft": syr_left,
            "minToEmpty": syr_left / self.cmd_rate * 60.0 if (syr_left is not None and self.cmd_rate > 0) else None,
            "controller": lr.get("controller"), "rateIdeal": (lr.get("rate") or {}).get("ideal"),
            "limitedBy": ((lr.get("rate") or {}).get("limitedBy") or []) + (["Cp_max"] if self.cpmax_limited else []),
            "prediction": lr.get("prediction"), "fallback": self.fallback,
            "nextRequestIn": None if self.next_req is None else max(0.0, self.next_req - self.clock.mono()),
            "warnings": self.warnings, "shadowDiff": self.shadow_diff, "logPath": self.log_path,
            "comm": {"lastOkAge": None if self.last_ok_t is None else max(0.0, t - self.last_ok_t),
                     "errors": self.comm_errors, "pollS": POLL_S,
                     "noReply": self.comm_gap_t is not None or (
                         self.last_ok_t is not None and t - self.last_ok_t > COMM_STALE_S)},
        }
        if full:
            fc = []
            S2 = S
            for j in range(0, 91):           # pump-off forecast, 15 min every 10 s
                fc.append([j * 10, sum(S2["p"]), sum(S2["e"])])
                S2 = E.advance(S2, 10 / 60, 0.0, self.K)
            with self.lock:
                snap["series"] = list(self.series)
                snap["log"] = list(self.logbuf[-80:])
                snap["events"] = list(self.events)
            snap["forecastOff"] = fc
        return snap

    def record_tick(self):
        t = self.clock.now()
        S, H = self.model_state(t)
        cp, ce = sum(S["p"]), sum(S["e"])
        el = t - self.t_start
        mml = self.model_ml(t)
        phase = ((self.last_resp or {}).get("controller") or {}).get("phase", "")
        pdv = self.pd_predict(H)
        bis_pred = None if not pdv else round(pdv["bis"], 1)
        row = [round(el, 1), self.target, cp, ce, self.cmd_rate, self.tvi, mml, bis_pred]
        with self.lock:
            self.series.append(row)
            if len(self.series) > 7200:               # keep the whole case: older half at half density
                self.series = self.series[:-3600][::2] + self.series[-3600:]
        self.csvw.writerow([local_time(t, " ")[:23], f"{el:.1f}", self.target, self.site, f"{cp:.5g}", f"{ce:.5g}",
                            self.cmd_rate, int(self.running), self.tvi, f"{mml:.3f}",
                            phase, "|".join(sorted(self.flags)), self.fault or "", self.state(),
                            f"{H['delivered']:.4g}", self.drug, f"{self.commanded_ml(t):.3f}",
                            "" if bis_pred is None else f"{bis_pred:.1f}"])
        self.csvf.flush()
        return cp, ce, phase, mml

    def term_line(self, cp, ce, phase, mml):
        st = {"fault": "FAULT", "bolus": "BOLUS", "pause": "PAUSE", "idle": "IDLE"}.get(
            self.state(), "RUN " if self.running else "STOP")
        nxt = "" if self.next_req is None else f" next {max(0, self.next_req - self.clock.mono()):4.1f}s"
        tvi = "----" if self.tvi is None else f"{self.tvi:6.2f}"
        tg = "-" if self.target is None else f"{self.target:g}"
        pre = f"P{self.index} " if self.a.n_pumps > 1 else ""
        fl = ",".join("IDLE(silenced)" if f == "IDLE" and self.idle_quiet else f for f in sorted(self.flags))
        print(f"[{local_time(self.clock.now())[11:19]}] {pre}{st} tgt {tg} {self.tunits} {self.site[0]} | "
              f"Cp {cp:6.3f} Ce {ce:6.3f} | rate {self.cmd_rate:6.2f} mL/h {phase:14s}| TVI {tvi} mL "
              f"(model {mml:6.2f}) | {fl or '-'}{nxt}",
              flush=True)

    # ---------------------------------------------------------- main loop
    def run(self, initial_target=None):
        self.t_start = self.clock.now()
        self.history.append({"time": E.format_time(self.t_start), "infusate": self.infusate, "source": "as50"})
        if initial_target is not None:
            self.cmdq.put(("target", initial_target, self.site))
        end_at = self.clock.mono() + self.a.minutes * 60 if self.a.minutes else None
        last_poll = last_term = -1e9
        if self.standby_since is None:
            self.standby_since = self.clock.mono()
        self.ready = True
        try:
            while not self.quit:
                m = self.clock.mono()
                try:
                    if m - last_poll >= POLL_S:
                        last_poll = m
                        self.poll()
                except Fault as f:
                    self.latch(str(f))
                except (AS50Timeout, AS50Error) as e:
                    self.latch(self._comm_fault_reason(e))
                try:
                    while True:
                        self._dispatch(self.cmdq.get_nowait())
                except queue.Empty:
                    pass
                try:
                    if self.bolus and m >= self.bolus["end"]:
                        b, self.bolus = self.bolus, None
                        self.apply_rate(0.0, f"bolus {b['dose']:g} {self.mass} done")
                        if self.target is not None and not self.paused:
                            self.event = True
                    active = self.target is not None and not self.fault and not self.paused and not self.bolus
                    if active:
                        due = self.next_req is None or m >= self.next_req
                        if (due or self.event) and m - self.last_req_sent >= 1.0:
                            self.event = False
                            self.cycle()
                        elif self.hold_until is not None and m >= self.hold_until and self.fallback_until is None:
                            fb_rate, fb_max = self.fallback
                            if self.cmd_rate == 0 and fb_rate == 0:
                                pass                    # planned stop (rule 4)
                            else:
                                new = min(fb_rate, self.cmd_rate) if self.cmd_rate > 0 else fb_rate
                                self.say(f"hold expired without a new command: fallback {new:g} mL/hr "
                                         f"for at most {fb_max:g} s", "warn")
                                self.apply_rate(new, "fallback")
                                self.fallback_until = self.hold_until + fb_max
                        elif self.fallback_until is not None and m >= self.fallback_until:
                            raise Fault("no valid controller response by the end of the fallback segment")
                except Fault as f:
                    self.latch(str(f))
                except (AS50Timeout, AS50Error) as e:
                    self.latch(self._comm_fault_reason(e))
                if end_at is not None and m >= end_at:
                    self.say(f"--minutes {self.a.minutes} reached: stopping")
                    break
                cp, ce, phase, mml = self.record_tick()
                if m - last_term >= self.a.term_every:
                    last_term = m
                    self.term_line(cp, ce, phase, mml)
                # wake at the next 1 s tick, or earlier for a due request / hold end / bolus end
                wake = [m + 1.0]
                if self.next_req is not None:
                    wake.append(max(self.next_req, self.last_req_sent + 1.0))
                if self.hold_until is not None and self.fallback_until is None:
                    wake.append(self.hold_until)
                if self.bolus:
                    wake.append(self.bolus["end"])
                self.clock.sleep(max(0.02, min(wake) - self.clock.mono()))
        except KeyboardInterrupt:
            self.say("Ctrl-C")
        finally:
            self.ready = False
            try:
                self.stop_pump("program exit")
            except Exception as e:  # noqa: BLE001
                self.say(f"final STOP failed: {e!r}; pump stops itself within 10 s (TMR)", "fault")
            self.csvf.close()
            self.jsonl.close()
            print(f"logs: {self.log_path}.csv / .jsonl", flush=True)


# --------------------------------------------------------------- terminal input
class Console:
    def __init__(self, ctls):
        self.ctls = ctls
        self.active = 0


def stdin_reader(con: Console):
    usage = "commands: t <value> [plasma|effect] | start | pause | stop | reset | bolus <dose> | p <1|2> | s | q"
    for line in sys.stdin:
        w = line.strip().split()
        if not w:
            continue
        c = w[0].lower()
        ctl = con.ctls[con.active]
        try:
            if c in ("t", "target") and len(w) >= 2:
                site = w[2].lower() if len(w) > 2 and w[2].lower() in ("plasma", "effect") else None
                ctl.cmdq.put(("target", float(w[1]), site))
            elif c in ("stop", "start", "pause", "reset"):
                ctl.cmdq.put((c,))
            elif c == "bolus" and len(w) >= 2:
                ctl.cmdq.put(("bolus", float(w[1])))
            elif c == "p" and len(w) >= 2 and w[1] in ("1", "2") and int(w[1]) <= len(con.ctls):
                con.active = int(w[1]) - 1
                print(f"active pump: {con.active + 1}", flush=True)
            elif c in ("q", "quit", "exit"):
                for x in list(con.ctls):
                    x.cmdq.put(("quit",))
                    if not x.ready:
                        x.quit = True              # a pump still waiting for REMOTE
                return
            elif c in ("s", "status"):
                ctl.cmdq.put(("detail",))
            else:
                print(usage, flush=True)
        except ValueError:
            print(usage, flush=True)


# --------------------------------------------------------------- status screen
def _f(x):
    if x is None or x == "":
        return None
    return float(x)


class StatusServer(ThreadingHTTPServer):
    """The status-screen server without the reverse name lookup that HTTPServer.server_bind does
    (socket.getfqdn of the bind address). On GitHub's macOS machines that lookup of 127.0.0.1 took 35 s
    with python.org's Python 3.14/3.15 and Homebrew's 3.14 (2026-12-11), and it runs before the pump is
    set up, so a simulated pump timed out while it waited. The name is only used in CGI headers."""

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "localhost", self.server_address[1]


def make_handler(app, token: str):
    page = open(os.path.join(HERE, "status.html"), encoding="utf-8").read().replace("__TOKEN__", token)
    sim_page = open(os.path.join(HERE, "pkpd.html"), encoding="utf-8").read().replace("__TOKEN__", token)
    ctls, a, con = app["ctls"], app["args"], app["console"]
    add_pump, remove_pump = app["add_pump"], app["remove_pump"]

    def meta():
        models = [{"key": k, "drug": v[0], "group": v[2], "label": v[3], "simOnly": k in P.SIM_ONLY_MODELS,
                   "opioids": k in P.OPIOID_MODELS, "pd": PD.pairs(k)} for k, v in P.MODELS.items()]
        pd_models = [{"key": k, "drug": v["drug"], "label": v["label"], "reference": v["reference"], "pk": list(v["pk"])}
                     for k, v in PD.PD_MODELS.items()]
        return {"banner": BANNER, "version": __version__, "sim": bool(a.sim), "speed": a.speed, "backend": a.backend,
                "interval": a.interval, "latency": a.latency, "nPumps": len(ctls), "maxPumps": MAX_PUMPS, "active": con.active,
                "models": models, "pdModels": pd_models, "drugs": DRUG_NAMES, "maxRate": a.max_rate,
                "lower": {d: P.DRUG_LIBRARY[d]["lower"] for d in DRUG_NAMES},
                "typical": {d: P.DRUG_LIBRARY[d]["typical"] for d in DRUG_NAMES},
                "bolusMax": SIM.BOLUS_MAX, "simMaxMinutes": SIM.MAX_MINUTES,
                "units": {d: P.base_units(d)[1] for d in DRUG_NAMES},
                "massUnits": {d: P.base_units(d)[0] for d in DRUG_NAMES},
                "upper": {d: P.DRUG_LIBRARY[d]["upper"] for d in DRUG_NAMES},
                "defaultConc": DEFAULT_CONC, "defaultCeAwake": DEFAULT_CE_AWAKE,
                "syringeMakers": SYRINGE_MAKERS, "syringeSizes": SYRINGE_SIZES,
                "hardMaxVolume": a.max_volume}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, ctype="application/json", extra=None):
            data = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj))

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            if u.path in ("/", "/index.html"):
                self._send(200, page, "text/html")
            elif u.path in ("/pkpd", "/pkpd.html"):       # PK/PD simulator (F3): a separate, read-only page
                self._send(200, sim_page, "text/html")
            elif u.path == "/api/meta":                  # models and limits for the simulator page; no pump state
                self._json(200, meta())
            elif u.path == "/api/state":
                self._json(200, {"meta": meta(), "pumps": [c.snapshot(full=True) for c in ctls]})
            elif u.path == "/api/events.csv":           # F11 record sheet, one row per record
                try:
                    c = ctls[int(q.get("pump", ["1"])[0]) - 1]
                except (ValueError, IndexError):
                    self._send(404, '{"error":"not found"}')
                    return
                import io
                buf = io.StringIO()
                w = csv.writer(buf)
                cols = ["time", "elapsed_min", "type", "bis", "sign", "drug", "amount", "unit", "text",
                        "cp", "ce", "target", "site", "bis_pred"]
                w.writerow(cols)
                with c.lock:
                    evs = list(c.events)
                for e in evs:
                    w.writerow([local_time(E.parse_time(e["t"]), " ")[:19], f"{e.get('elapsed', 0) / 60:.2f}"]
                               + [f"{e[k]:g}" if isinstance(e.get(k), float) else e.get(k, "") for k in cols[2:]])
                self._send(200, ("\ufeff" + buf.getvalue()).encode("utf-8"), "text/csv",
                           {"Content-Disposition": f'attachment; filename="{os.path.basename(c.log_path)}_events.csv"'})
            elif u.path == "/api/ports":              # serial adapters for adding pump 2
                used = {port_key(c.port_label) for c in ctls}
                found = serial_ports()
                self._json(200, {"sim": bool(a.sim), "n": len(ctls), "max": MAX_PUMPS,
                                 "ports": [{"port": x, "inUse": port_key(x) in used} for x in found]})
            elif u.path == "/api/csv":
                try:
                    c = ctls[int(q.get("pump", ["1"])[0]) - 1]
                    data = open(c.log_path + ".csv", "rb").read()
                except (ValueError, IndexError, OSError):
                    self._send(404, '{"error":"not found"}')
                    return
                self._send(200, data, "text/csv",
                           {"Content-Disposition": f'attachment; filename="{os.path.basename(c.log_path)}.csv"'})
            else:
                self._send(404, '{"error":"not found"}')

        def do_POST(self):
            if self.headers.get("X-TCI-Token") != token:
                self._send(403, '{"error":"token"}')
                return
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                self._send(400, '{"error":"json"}')
                return
            path = self.path
            if path == "/api/addpump":
                ok, msg = add_pump(str(body.get("port") or ""))
                self._json(200 if ok else 409, {"ok": ok, "msg": msg})
                return
            if path in ("/api/simulate", "/api/plan"):
                # PK/PD simulator: pure functions of the request (tci_pkpd). They are answered here,
                # before any pump is looked up, and are given no controller, device or lock.
                try:
                    if path == "/api/simulate":
                        out = SIM.simulate(body, max_rate_ml_h=a.max_rate, rate_floor=as50_floor)
                    else:
                        out = SIM.solve(body, max_rate_ml_h=a.max_rate)
                except SIM.SimError as e:
                    self._json(400, {"ok": False, "msg": str(e)})
                    return
                except (KeyError, TypeError, ValueError, AttributeError, ZeroDivisionError, OverflowError) as e:
                    self._json(400, {"ok": False, "msg": f"입력 오류: {e}"})
                    return
                self._json(200, out)
                return
            try:
                idx = int(body.get("pump", con.active + 1)) - 1
                c = ctls[idx]
            except (ValueError, IndexError, TypeError):
                self._json(400, {"ok": False, "msg": "pump 번호"})
                return
            try:
                if path == "/api/preview":
                    cfg = normalize_config(body["cfg"], a.max_volume, "local")
                    K = build_K(cfg)
                    self._json(200, {"ok": True, "model": model_summary(K), "pd": PD.summary(build_PD(cfg, K))})
                    return
                if path == "/api/active":
                    con.active = idx
                    self._json(200, {"ok": True, "msg": f"Pump{idx + 1} 선택"})
                    return
                if path == "/api/removepump":
                    ok, msg = remove_pump(idx)
                    self._json(200 if ok else 409, {"ok": ok, "msg": msg})
                    return
                if path in ("/api/target", "/api/preset"):
                    v = float(body["value"])
                    site = body.get("site") if body.get("site") in ("plasma", "effect") else None
                    ok, msg = c.request("target" if path == "/api/target" else "preset", v, site)
                elif path in ("/api/stop", "/api/reset", "/api/start", "/api/pause"):
                    ok, msg = c.request(path.rsplit("/", 1)[1])
                elif path == "/api/pumpreset":
                    ok, msg = c.request("pumpreset", timeout=30.0)
                elif path == "/api/bolus":
                    ok, msg = c.request("bolus", float(body["dose"]))
                elif path == "/api/cpmax":
                    ok, msg = c.request("cpmax", _f(body.get("value")))
                elif path == "/api/ceawake":
                    ok, msg = c.request("ceawake", float(body["value"]))
                elif path == "/api/config":
                    cfg = normalize_config(body["cfg"], c.hard_max_volume, a.backend)
                    K = build_K(cfg)
                    build_PD(cfg, K)                    # refuse a PD model that cannot be built, before applying
                    ok, msg = c.request("config", cfg, K)
                elif path == "/api/syringe":
                    ok, msg = c.request("syringe", str(body["syringe"]), float(body["conc"]), _f(body.get("volPresent")))
                elif path == "/api/event":
                    ev = {k: body.get(k) for k in ("type", "sign", "drug", "amount", "unit", "text")}
                    ev = {k: (str(v)[:200] if v is not None else None) for k, v in ev.items()}
                    ev["bis"] = _num(body.get("bis"), "BIS", 0, 100, allow_none=True)
                    ok, msg = c.request("event", ev)
                else:
                    self._send(404, '{"error":"not found"}')
                    return
            except ConfigError as e:
                self._json(400, {"ok": False, "msg": str(e)})
                return
            except (KeyError, TypeError, ValueError) as e:
                self._json(400, {"ok": False, "msg": f"입력 오류: {e}"})
                return
            self._json(200 if ok else 409, {"ok": ok, "msg": msg})
    return H


# --------------------------------------------------------------- main
def main():
    global CLOCK_OFFSET
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--version", action="version", version=f"AS50 TCI {__version__}")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--port", help="serial device of the AS50 (e.g. /dev/cu.usbserial-XXXX, /dev/ttyUSB0, COM3)")
    g.add_argument("--sim", action="store_true", help="simulated pump (no hardware)")
    ap.add_argument("--port2", help="serial device of a second AS50 (pump 2)")
    ap.add_argument("--pumps", type=int, default=1, choices=[1, 2], help="with --sim: number of simulated pumps")
    pump_models = [k for k in P.MODELS if k not in P.SIM_ONLY_MODELS]
    ap.add_argument("--model", default="propofol:eleveld", choices=pump_models)
    ap.add_argument("--model2", default="remifentanil:minto", choices=pump_models, help="pump 2 model")
    ap.add_argument("--pd", default="none", choices=["none", "auto"] + list(PD.PD_MODELS),
                    help="predicted BIS next to Cp/Ce, display and logs only (auto: the model's own PD "
                         "model when it has one; also F2 'PD Model')")
    ap.add_argument("--opioids", action="store_true",
                    help="remimazolam:eleveld-paper only: opioids present (CL x exp(-0.139340), Eleveld 2025)")
    ap.add_argument("--target", type=float, help="starting target (drug units): starts TCI at once; "
                                                 "omit to set it on the status screen and press F5")
    ap.add_argument("--site", default="effect", choices=["effect", "plasma"])
    ap.add_argument("--conc", type=float, required=False, help="syringe concentration in mg/mL (mcg/mL for ng/mL drugs)")
    ap.add_argument("--conc2", type=float, help="pump 2 syringe concentration")
    ap.add_argument("--weight", type=float, default=70)
    ap.add_argument("--height", type=float, default=170)
    ap.add_argument("--age", type=float, default=50)
    ap.add_argument("--sex", default="male", choices=["male", "female"])
    ap.add_argument("--patient-id", default="")
    ap.add_argument("--cp-max", type=float, help="plasma ceiling for effect-site TCI (Ctrl+M on the screen)")
    ap.add_argument("--ce-awake", type=float, help="awake concentration for the wake-up time")
    ap.add_argument("--backend", default="local", choices=["local", "stanpumpr"])
    ap.add_argument("--server", default="http://127.0.0.1:8000", help="stanpumpR API base URL")
    ap.add_argument("--interval", type=float, default=10.0, help="controller interval, s")
    ap.add_argument("--latency", type=float, default=1.5, help="request-to-pump latency, s")
    ap.add_argument("--max-rate", type=float, default=438.0, help="extra ceiling on the pump's MAXRATE, mL/hr")
    ap.add_argument("--max-volume", type=float, default=50.0,
                    help="stop and fault at this volume, mL (hard ceiling: the screen can only lower it)")
    ap.add_argument("--syringe", default="T,60", help="SYRINGE code (default T,60, as in the 35 mL bench test)")
    ap.add_argument("--remote-wait", type=float, default=300, help="seconds to wait for REMOTE CONTROL Y + LOCK")
    ap.add_argument("--no-idle-silence", dest="idle_silence", action="store_false",
                    help="do not send SILENCE for PUMP IS IDLE while the pump is stopped on purpose")
    ap.add_argument("--syringe-ml", type=float, help="volume loaded in the syringe, mL (for syringe-empty prediction)")
    ap.add_argument("--minutes", type=float, help="stop after this many minutes")
    ap.add_argument("--http-port", type=int, default=8765)
    ap.add_argument("--no-http", action="store_true")
    ap.add_argument("--no-stdin", action="store_true")
    ap.add_argument("--term-every", type=float, default=2.0, help="seconds between terminal status lines")
    ap.add_argument("--speed", type=float, default=1.0, help="time acceleration (only with --sim --backend local)")
    ap.add_argument("--sim-alarm-after", type=float, help="sim: occlusion alarm this many s after start")
    ap.add_argument("--sim-reject-running", action="store_true", help="sim: refuse PRIRATE while running")
    ap.add_argument("--sim-failsafe-after", type=float, default=None,
                    help="sim: seconds after the first start, the pump goes silent like a fail-safe (M016015)")
    ap.add_argument("--no-clock-check", dest="clock_check", action="store_false",
                    help="do not compare the Mac clock with internet time (time.apple.com) at start-up")
    ap.add_argument("--no-trace", dest="trace", action="store_false",
                    help="do not write logs/serial_<time>.log (every message to/from the pump)")
    ap.add_argument("--sim-prirate-gap", type=float, default=0.0,
                    help="sim: seconds of no flow after each rate change while running (bench: about 1 s)")
    ap.add_argument("--sim-stop-lag", type=float, default=3.0,
                    help="sim: seconds STATUS keeps RUNNING after STOP (bench 2026-12-04: 2-4 s)")
    ap.add_argument("--sim-residual", action="store_true",
                    help="sim: the pump starts with a rate, VTBI and TVI left from an earlier session")
    ap.add_argument("--sim-idle-sticky", action="store_true",
                    help="sim: IDLE status bit stays set after a restart (reset only by a keypress, App. B)")
    ap.add_argument("--yes", action="store_true", help="skip the WATER ONLY confirmation")
    a = ap.parse_args()

    if a.speed != 1.0 and not (a.sim and a.backend == "local"):
        ap.error("--speed is only for --sim with --backend local")
    a.n_pumps = (a.pumps if a.sim else (2 if a.port2 else 1))
    used = [a.model, a.model2][:a.n_pumps]
    if a.pd not in ("none", "auto") and not any(a.pd in PD.pairs(m) for m in used):
        ap.error(f"--pd {a.pd} belongs to {', '.join(PD.PD_MODELS[a.pd]['pk'])}, not to {', '.join(used)}")
    if a.opioids and not any(m in P.OPIOID_MODELS for m in used):
        ap.error(f"--opioids has a term only in {', '.join(sorted(P.OPIOID_MODELS))}")

    def cfg_for(model, conc):
        drug = P.MODELS[model][0]
        return {"patient": {"id": a.patient_id, "age": a.age, "sex": a.sex, "weight": a.weight,
                            "height": a.height, "scr": None},
                "model": model, "drug": drug, "site": a.site, "target": a.target,
                "cpMax": a.cp_max, "ceAwake": a.ce_awake if a.ce_awake is not None else DEFAULT_CE_AWAKE[drug],
                "conc": conc if conc is not None else DEFAULT_CONC[drug], "volPresent": a.syringe_ml,
                "maxVolume": a.max_volume, "syringe": a.syringe, "custom": None, "tpeakAdjust": None,
                "opioids": a.opioids and model in P.OPIOID_MODELS,
                "pd": (a.pd if a.pd in PD.pairs(model) else None) if a.pd != "auto" else (PD.pairs(model) or [None])[0]}

    print("=" * 78 + f"\n  {BANNER}   (AS50 TCI v{__version__})\n" + "=" * 78, flush=True)
    clock_note = f"log times are local time ({TZ_LABEL})"
    if not a.sim and a.clock_check:
        off, src = ntp_offset()
        if off is None:
            clock_note += f"; internet time not reached ({src}), so they follow the Mac clock"
        elif abs(off) >= NTP_FIX_S:
            CLOCK_OFFSET = off
            clock_note += (f"; the Mac clock is {off:+.1f} s off internet time ({src}), so they are corrected "
                           "by that (to fix the Mac: System Settings > General > Date & Time > set automatically)")
        else:
            clock_note += f"; the Mac clock matches internet time ({src}, {off * 1000:+.0f} ms)"
    print(f"   clock: {clock_note}", flush=True)
    clock = Clock(a.speed)

    def sim_dev():
        from sim_as50 import SimAS50
        return SimAS50(reply_delay=0.15 / a.speed, reject_rate_change_running=a.sim_reject_running,
                       alarm_after=a.sim_alarm_after, idle_sticky=a.sim_idle_sticky,
                       stop_lag=a.sim_stop_lag, failsafe_after=a.sim_failsafe_after,
                       prirate_gap=a.sim_prirate_gap, residual=a.sim_residual, clock=clock.mono)

    devs, labels = [], []
    if a.sim:
        for _ in range(a.n_pumps):
            devs.append(sim_dev())
            labels.append(f"SIM x{a.speed:g}")
    else:
        from as50 import AS50
        if not a.yes:
            ans = input("Syringe filled with WATER, nothing connected to a person, pump in REMOTE/LOCK? "
                        "type WATER to continue: ")
            if ans.strip().upper() != "WATER":
                raise SystemExit("not confirmed")
        tracer = make_tracer(a.port) if a.trace else None
        devs.append(AS50(a.port, log=tracer))
        labels.append(a.port)
        if a.port2:
            devs.append(AS50(a.port2, log=make_tracer(a.port2, "p2") if a.trace else None))
            labels.append(a.port2)

    def intro(c):
        c.say(f"clock: {clock_note}")
        c.say(f"model {c.K['label']}: {c.K['reference']}")
        c.say_pd()
        c.say(f"patient {a.weight:g} kg {a.height:g} cm {a.age:g} y {a.sex}; syringe {c.infusate['concentration']:g} "
              f"{c.mass}/mL; backend {a.backend}; interval {a.interval:g} s latency {a.latency:g} s; "
              f"cap {c.max_volume:g} mL")

    try:
        ctls = [Controller(a, devs[0], clock, 1, cfg_for(a.model, a.conc), labels[0])]
        if len(devs) > 1:
            ctls.append(Controller(a, devs[1], clock, 2, cfg_for(a.model2, a.conc2), labels[1]))
    except ConfigError as e:
        raise SystemExit(f"configuration: {e}")
    for c in ctls:
        intro(c)
    con = Console(ctls)
    threads = []
    pump_lock = threading.Lock()

    def pump_body(c, initial_target):
        """Pump 2 (and any pump added on the screen): set-up waits for REMOTE in its own thread, so
        pump 1 keeps running; a failed set-up stays on the screen with its reason until removed."""
        try:
            c.setup_pump()
        except BaseException as e:  # noqa: BLE001 - SystemExit from set-up, serial errors
            c.setup_error = str(e) or e.__class__.__name__
            c.say(f"set-up stopped: {c.setup_error}", "fault")
            return
        c.run(initial_target=initial_target)

    def start_thread(c, initial_target, setup_here):
        th = threading.Thread(target=c.run if setup_here else pump_body,
                              args=() if setup_here else (c, initial_target),
                              kwargs={"initial_target": initial_target} if setup_here else {},
                              daemon=True, name=c.name)
        c.thread = th
        th.start()
        threads.append(th)

    def add_pump(port):
        with pump_lock:
            if len(ctls) >= MAX_PUMPS:
                return False, f"펌프는 최대 {MAX_PUMPS}대입니다"
            if a.sim:
                dev, label = sim_dev(), f"SIM x{a.speed:g}"
            else:
                if not port:
                    return False, "연결할 시리얼 포트를 고르세요"
                if any(port_key(c.port_label) == port_key(port) for c in ctls):
                    return False, f"{port}는 이미 쓰고 있습니다"
                from as50 import AS50
                try:
                    dev = AS50(port, log=make_tracer(port, f"p{len(ctls) + 1}") if a.trace else None)
                except Exception as e:  # noqa: BLE001
                    return False, f"{port}를 열 수 없습니다 ({e})"
                label = port
            try:
                c = Controller(a, dev, clock, len(ctls) + 1, cfg_for(a.model2, a.conc2), label)
            except ConfigError as e:
                dev.close()
                return False, f"설정 오류: {e}"
            ctls.append(c)
            a.n_pumps = len(ctls)
            intro(c)
            c.say(f"{c.name} added on the status screen ({label}); waiting for REMOTE CONTROL Y + LOCK")
            start_thread(c, None, False)
        return True, f"{c.name} 연결 중 ({label}). 그 펌프에서 REMOTE CONTROL Y + LOCK을 누른 뒤 F2로 약물·모델을 정하세요"

    def remove_pump(idx):
        with pump_lock:
            if idx == 0 or idx != len(ctls) - 1:
                return False, "Pump1은 뺄 수 없습니다 (프로그램 종료는 터미널에서 q)"
            c = ctls[idx]
            if c.ready and (c.running or "RUNNING" in c.flags or c.bolus
                            or (c.target not in (None, 0.0) and not c.paused)):
                return False, f"{c.name}가 작동 중입니다. F7로 정지한 뒤 연결을 끊으세요"
            if c.ready:
                c.cmdq.put(("quit",))              # control loop ends with STOP and closes its logs
            c.quit = True                          # also cancels a set-up still waiting for REMOTE
            th = getattr(c, "thread", None)
            if th is not None:
                th.join(15)
                if th.is_alive():
                    return False, f"{c.name} 종료를 기다리는 중입니다. 잠시 뒤 다시 누르세요"
            try:
                c.dev.close()
            except Exception:  # noqa: BLE001
                pass
            ctls.remove(c)
            if th in threads:
                threads.remove(th)
            a.n_pumps = len(ctls)
            if con.active >= len(ctls):
                con.active = 0
        return True, (f"{c.name} 연결을 끊었습니다. 펌프가 아직 원격 모드면 10초 뒤 COMM TIMEOUT이 울립니다"
                      " (정상, 펌프에서 LOCK으로 원격 해제)" if not a.sim else f"{c.name} 제거")

    # The status screen starts before the pumps are set up, so nothing slow sits between
    # TMR=10,2 and the first poll of the control loop.
    if not a.no_http:
        token = secrets.token_hex(12)
        srv = StatusServer(("127.0.0.1", a.http_port),
                           make_handler({"ctls": ctls, "args": a, "console": con,
                                         "add_pump": add_pump, "remove_pump": remove_pump}, token))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f"   status screen: http://127.0.0.1:{a.http_port}/", flush=True)
    ctls[0].setup_pump()                           # pump 1: a failed set-up ends the program, as before
    start_thread(ctls[0], a.target, True)
    for c in ctls[1:]:
        start_thread(c, a.target, False)
    if not a.no_stdin:
        threading.Thread(target=stdin_reader, args=(con,), daemon=True).start()
        print("commands: t <value> [plasma|effect] | start | pause | stop | reset | bolus <dose> | p <1|2> | s | q",
              flush=True)
    try:
        while ctls[0].thread.is_alive() or any(th.is_alive() for th in list(threads)):
            for th in list(threads):
                th.join(0.5)
    except KeyboardInterrupt:
        print("Ctrl-C: stopping", flush=True)
        for c in list(ctls):
            c.quit = True
        for th in list(threads):
            th.join(15)


if __name__ == "__main__":
    main()
