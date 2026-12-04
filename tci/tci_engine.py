"""Local TCI controller: a Python port of the stanpumpR TCI API v1 computation.

BENCH / WATER ONLY. Not validated for clinical use.

Ported from stanpumpR (Steven L. Shafer), R/tci.R tciRate() and R/tci-api.R
tciApiCompute(), API contract docs/tci-api.md v1.0. stanpumpR is MIT licensed,
Copyright (c) 2019-2026 Steven L. Shafer and contributors (../../NOTICE.md). The algorithm is
Shafer SL, Gregg KM, J Pharmacokinet Biopharm 1992;20:147-169 (PMID 1629794):
plasma mode is the Bailey-Shafer deficit rule, effect mode the largest rate
whose effect-site curve just touches the target, hand-off to plasma within 5%.

`compute(request, K, received_at)` takes the same JSON request the stanpumpR
server takes (dict) and returns a response dict of the same shape, so the
controller can use either backend. K comes from tci_pk.resolve_model(), which
is how the classic models (Schnider, modified Marsh, Minto) run with the same
controller. Validated against stanpumpR's own outputs (FauxTCI fixtures) by
test_tci_engine.py.

Only what the bench controller needs is ported: rate-change, delivered,
bolus and infusate history events; mL/hr, mg/hr, mg/min, mcg/hr, mcg/min,
mcg/kg/min, mg/kg/hr pump units. Request validation is lighter than the
server's (the controller builds the requests itself).
"""
from __future__ import annotations

import bisect
import math
import re
from datetime import datetime, timezone

TCI_PLASMA_SWITCH = 0.05
ON_TARGET = 0.01
LOOKAHEAD_MAX = 30000.0      # s
LOOKAHEAD_EXACT_STEPS = 300
LOOKAHEAD_MAX_STEP = 60.0    # s
DELIVERY_TOLERANCE = 0.02
DELIVERY_TOLERANCE_ML = 0.5
CLOCK_SKEW = 2.0
SERVER_SKEW = 30.0
API_VERSION = "1.0"


class TciError(Exception):
    def __init__(self, code, message, pointer=""):
        super().__init__(f"{code}: {message} ({pointer})")
        self.code, self.message, self.pointer = code, message, pointer


# --------------------------------------------------------------- time
_TIME_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[Tt ](\d{2}):(\d{2}):(\d{2})(\.\d+)?([Zz]|[+-]\d{2}:?\d{2})$")


def parse_time(s: str) -> float:
    """RFC 3339 with Z or a numeric offset -> seconds since the epoch."""
    if not isinstance(s, str):
        raise TciError("INVALID_TYPE", "time must be an RFC 3339 string")
    m = _TIME_RE.match(s.strip())
    if not m:
        raise TciError("TIME_INVALID", f"{s!r} is not an RFC 3339 time with Z or offset")
    y, mo, d, h, mi, se, frac, off = m.groups()
    base = datetime(int(y), int(mo), int(d), int(h), int(mi), int(se), tzinfo=timezone.utc).timestamp()
    if frac:
        base += float(frac)
    if off not in ("Z", "z"):
        sign = 1 if off[0] == "+" else -1
        digits = off[1:].replace(":", "")
        base -= sign * (int(digits[:2]) * 3600 + int(digits[2:]) * 60)
    return base


def format_time(secs: float) -> str:
    # stanpumpR: UTC, milliseconds, 'Z'
    ms = int(round(secs * 1000))      # R round(): half to even
    dt = datetime.fromtimestamp(ms // 1000, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S") + f".{ms % 1000:03d}Z"


def now_string() -> str:
    import time
    return format_time(time.time())


# --------------------------------------------------------------- units
def mass_factor(token, base):
    if token == base:
        return 1.0
    return 1000.0 if token == "mg" else 1 / 1000.0


def unit_factor(units, base, weight, conc_base):
    """base units (per minute for a rate) in one unit of `units`."""
    parts = units.split("/")
    mass = parts[0]
    per_kg = "kg" in parts[1:]
    per_hour = parts[-1] == "hr" and len(parts) > 1
    f = conc_base if mass == "mL" else mass_factor(mass, base)
    if per_kg:
        f *= weight
    if per_hour:
        f /= 60.0
    return f


def infusate_base(inf, base):
    if inf is None:
        return float("nan")
    return inf["concentration"] * mass_factor(inf["units"].replace("/mL", ""), base)


# --------------------------------------------------------------- closed form
def r_seq(frm, to, by):
    """R's seq(from, to, by) for by > 0 (seq.default)."""
    dl = to - frm
    n = int(dl / by + 1e-10)
    return [min(frm + j * by, to) for j in range(n + 1)]


def _exp(x):
    return math.exp(x)


def advance(S, dt, rate, K):
    if dt <= 0:
        return S
    p = [S["p"][i] * _exp(-K["lambda3"][i] * dt) + K["pinf"][i] * rate * (1 - _exp(-K["lambda3"][i] * dt))
         for i in range(3)]
    e = [S["e"][i] * _exp(-K["lambda4"][i] * dt) + K["einf"][i] * rate * (1 - _exp(-K["lambda4"][i] * dt))
         for i in range(4)]
    return {"p": p, "e": e}


def conc(S, K, site, tau=0.0):
    if site == "effect":
        return sum(S["e"][i] * _exp(-K["lambda4"][i] * tau) for i in range(4))
    return sum(S["p"][i] * _exp(-K["lambda3"][i] * tau) for i in range(3))


def tci_rate(p, e, CT, site, dt, K):
    """Shafer-Gregg rate (base/min) for the coming interval dt (min). R/tci.R tciRate()."""
    if CT <= 0:
        return 0.0, False
    Ce = sum(e)
    effect_mode = site == "effect" and K["ke0"] > 0 and abs(Ce - CT) >= TCI_PLASMA_SWITCH * CT
    if not effect_mode:
        Pd = sum(p[i] * _exp(-K["lambda3"][i] * dt) for i in range(3))
        Pu = sum(K["pinf"][i] * (1 - _exp(-K["lambda3"][i] * dt)) for i in range(3))
        rate = (CT - Pd) / Pu
    else:
        taus = r_seq(dt, dt + K["tPeak"] + 10 / 60, 1 / 60)
        lam = K["lambda4"]
        grow = []
        finite = True
        for l in lam:
            try:
                g = math.exp(l * dt) - 1
            except OverflowError:
                g = math.inf
            if not math.isfinite(g):
                finite = False
            grow.append(g)
        best = None
        for tau in taus:
            M = [_exp(-l * tau) for l in lam]
            B = sum(e[i] * M[i] for i in range(4))
            if finite:
                E = sum(K["einf"][i] * grow[i] * M[i] for i in range(4))
            else:
                E = sum(K["einf"][i] * (_exp(-lam[i] * (tau - dt)) - M[i]) for i in range(4))
            if E > 0:
                q = (CT - B) / E
                if best is None or q < best:
                    best = q
        rate = best if best is not None else 0.0
    return max(0.0, rate), effect_mode


def states_from_history(H, K):
    p = [0.0] * 3
    e = [0.0] * 4
    for start, end, rate in H["pieces"]:
        if rate == 0 or end <= start:
            continue
        for i in range(3):
            l = K["lambda3"][i]
            p[i] += K["pinf"][i] * _exp(l * end) * (-math.expm1(-l * (end - start))) * rate
        for i in range(4):
            l = K["lambda4"][i]
            e[i] += K["einf"][i] * _exp(l * end) * (-math.expm1(-l * (end - start))) * rate
    for t, amount in H["boluses"]:
        for i in range(3):
            p[i] += K["pbolus"][i] * _exp(K["lambda3"][i] * t) * amount
        for i in range(4):
            e[i] += K["ebolus"][i] * _exp(K["lambda4"][i] * t) * amount
    return {"p": p, "e": e}


def peak(S, K):
    if K["ke0"] <= 0:
        return None
    best = None
    for tau in r_seq(0.0, K["tPeak"] + 10 / 60, 1 / 60):
        c = conc(S, K, "effect", tau)
        if best is None or c > best[0]:
            best = (c, tau)
    return {"ce": best[0], "tau": best[1]}


def decrement(S, K, site, level, horizon_seconds=LOOKAHEAD_MAX):
    if conc(S, K, site) <= level:
        return 0.0, False
    horizon = horizon_seconds / 60
    m = max(3, min(3001, int(math.ceil(horizon_seconds / 10)) + 1))
    grid = [horizon * j / (m - 1) for j in range(m)]
    k = next((j for j, g in enumerate(grid) if conc(S, K, site, g) <= level), None)
    if k is None:
        return None, True
    from tci_pk import uniroot
    root = uniroot(lambda tau: conc(S, K, site, tau) - level, grid[k - 1], grid[k], tol=1e-10)
    return root * 60, False


def limit(ideal, pump):
    value = ideal
    limited = []
    if value > pump["maxRate"]:
        value = pump["maxRate"]
        limited.append("maxRate")
    mn = pump.get("minRate")
    if mn is not None and 0 < value < mn:
        value = 0.0
        limited.append("minRate")
    res = pump.get("rateResolution")
    if res is not None and value > 0:
        k = math.floor(value / res + 1e-9)
        rounded = k * res
        if rounded > value:
            rounded = value if rounded - value <= 1e-9 * max(value, res) else (k - 1) * res
        if abs(rounded - value) > 1e-12 * max(value, res):
            limited.append("rateResolution")
        value = rounded
    return value, limited


def plan(S, CT, site, interval, K, pump, rate_factor):
    rate, effect_mode = tci_rate(S["p"], S["e"], CT, site, interval / 60, K)
    if rate * sum(K["pinf"]) <= 1e-6 * CT:
        rate = 0.0
    ideal = rate / rate_factor
    value, limited = limit(ideal, pump)
    return {"plan": "off" if CT <= 0 else ("effectSite" if effect_mode else "plasma"),
            "idealBase": rate, "ideal": ideal, "value": value, "limitedBy": limited,
            "base": value * rate_factor}


def step_conc(K, site, tau):
    if site == "effect":
        return sum(K["einf"][i] * (1 - _exp(-K["lambda4"][i] * tau)) for i in range(4))
    return sum(K["pinf"][i] * (1 - _exp(-K["lambda3"][i] * tau)) for i in range(3))


def target_reached(S, CT, site, interval, K, pump, rate_factor):
    """Minutes until the controlled concentration is within 1% under closed loop, or None."""
    if CT <= 0:
        return None
    band = ON_TARGET * CT
    within = lambda x: abs(x - CT) <= band
    controlled = lambda s: sum(s["e"]) if site == "effect" else sum(s["p"])
    horizon = LOOKAHEAD_MAX / 60
    c0 = controlled(S)
    if within(c0):
        return 0.0
    if c0 < CT - band:
        cap = limit(pump["maxRate"], pump)[0] * rate_factor
        n = int(math.floor(horizon / (10 / 60) + 1e-9)) + 1
        if all(conc(S, K, site, j * 10 / 60) + cap * step_conc(K, site, j * 10 / 60) < CT - band
               for j in range(n)):
            return None
    eff_mode = lambda ce: site == "effect" and abs(ce - CT) >= TCI_PLASMA_SWITCH * CT
    sign = lambda x: (x > 0) - (x < 0)
    dt = interval / 60
    t = 0.0
    plans = 0
    while t < horizon - 1e-9:
        c0 = controlled(S)
        if within(c0):
            return t
        pl = plan(S, CT, site, dt * 60, K, pump, rate_factor)
        plans += 1
        if pl["idealBase"] == 0:
            m = min(int(math.ceil((horizon - t) / dt - 1e-9)), 3000)
            mode0 = eff_mode(sum(S["e"]))
            k_hit = None
            tau_m = dt * m
            for j in range(1, m + 1):
                tau = dt * j
                cp = conc(S, K, "plasma", tau)
                ce = conc(S, K, "effect", tau)
                cc = ce if site == "effect" else cp
                if within(cc) or sign(cc - CT) != sign(c0 - CT) or eff_mode(ce) != mode0 or \
                        (not mode0 and cp < CT):
                    k_hit = j
                    if within(cc):
                        return t + tau
                    break
            if k_hit is None and t + tau_m >= horizon - 1e-9:
                return None
            jump = m if k_hit is None else k_hit - 1
            if jump >= 1:
                tj = dt * jump
                S = {"p": [S["p"][i] * _exp(-K["lambda3"][i] * tj) for i in range(3)],
                     "e": [S["e"][i] * _exp(-K["lambda4"][i] * tj) for i in range(4)]}
                t += tj
                continue
        S = advance(S, dt, pl["base"], K)
        t += dt
        if plans >= LOOKAHEAD_EXACT_STEPS:
            dt = min(dt * 1.1, LOOKAHEAD_MAX_STEP / 60)
    if within(controlled(S)):
        return t
    return None


# --------------------------------------------------------------- history
def build_history(history, now, base, weight, infusate, warnings):
    """History events -> pieces (start,end,rate base/min, minutes rel. to now), boluses, etc."""
    rates, segs, bols, infs = [], [], [], []

    def rel(ts, ptr):
        late = parse_time(ts) - now
        if late > CLOCK_SKEW:
            raise TciError("HISTORY_IN_FUTURE", f"{ptr} is {late:.3f} s after now", ptr)
        if late > 0:
            warnings.append({"code": "HISTORY_CLOCK_SKEW", "message": f"{ptr} clamped to now", "pointer": ptr})
            late = 0.0
        return late / 60

    for i, ev in enumerate(history):
        ptr = f"/history/{i}"
        if "rate" in ev:
            rates.append((rel(ev["time"], ptr + "/time"), float(ev["rate"]), ev["units"]))
        elif "delivered" in ev:
            segs.append((rel(ev["from"], ptr + "/from"), rel(ev["to"], ptr + "/to"),
                         float(ev["delivered"]), ev["units"]))
        elif "bolus" in ev:
            bols.append((rel(ev["time"], ptr + "/time"), float(ev["bolus"]), ev["units"]))
        elif "infusate" in ev:
            infs.append((rel(ev["time"], ptr + "/time"), ev["infusate"]))
        else:
            raise TciError("HISTORY_INVALID", "unknown history event", ptr)
    rates.sort(key=lambda r: r[0])
    segs.sort(key=lambda s: s[0])
    bols.sort(key=lambda b: b[0])
    infs.sort(key=lambda x: x[0])
    for a, b in zip(rates, rates[1:]):
        if a[0] == b[0]:
            raise TciError("HISTORY_INVALID", "two rate changes at the same instant", "/history")

    conc0 = infusate_base(infusate, base)
    inf_times = [x[0] for x in infs]
    inf_conc = [infusate_base(x[1], base) for x in infs]

    def conc_at(t):
        k = bisect.bisect_right(inf_times, t)
        return inf_conc[k - 1] if k > 0 else conc0

    flat = [s for s in segs if s[1] <= s[0]]
    segs = [s for s in segs if s[1] > s[0]]
    bounds = sorted(set([r[0] for r in rates] + [s[0] for s in segs] + [s[1] for s in segs] +
                        inf_times + [0.0]))
    bounds = [b for b in bounds if b <= 0]
    rate_times = [r[0] for r in rates]
    seg_from = [sg[0] for sg in segs]
    pieces = []
    for start, end in zip(bounds[:-1], bounds[1:]):
        value, units = None, None
        k = bisect.bisect_right(rate_times, start)
        if k > 0:
            value, units = rates[k - 1][1], rates[k - 1][2]
        k = bisect.bisect_right(seg_from, start)
        if k > 0 and start < segs[k - 1][1]:
            sg = segs[k - 1]
            value, units = sg[2] / (sg[1] - sg[0]), sg[3]
        rate = unit_factor(units, base, weight, conc_at(start)) * value if units else 0.0
        pieces.append((start, end, rate))
    boluses = [(t, unit_factor(u, base, weight, conc_at(t)) * a) for t, a, u in bols]
    flat_amounts = [unit_factor(u, base, weight, conc_at(f)) * d for f, t, d, u in flat]
    boluses += [(f[0], a) for f, a in zip(flat, flat_amounts)]
    running = unit_factor(rates[-1][2], base, weight, conc0) * rates[-1][1] if rates else 0.0
    delivered = sum(r * (e - s) for s, e, r in pieces) + sum(flat_amounts)
    return {"pieces": pieces, "boluses": boluses, "runningRate": running, "delivered": delivered,
            "concBase": conc0}


# --------------------------------------------------------------- the request
def compute(request, K, received_at=None):
    """One TCI API v1 computation. `K` from tci_pk.resolve_model()."""
    import time as _time
    warnings = []
    req = request
    drug = req["drug"]
    if drug != K["drug"]:
        raise TciError("DRUG_MISMATCH", f"request drug {drug} but model is for {K['drug']}", "/drug")
    now_text = req["now"]
    now = parse_time(now_text)
    patient = req["patient"]
    weight = float(patient["weight"])
    base = K["massUnits"]
    tunits = K["concentrationUnits"]
    target = req["target"]
    if target["units"] != tunits:
        raise TciError("UNITS_MISMATCH", f"target units must be {tunits}", "/target/units")
    CT = float(target["value"])
    site = target.get("site", "effect")
    timing = req.get("timing", {})
    L = float(timing.get("latency", 1.5))
    I = float(timing.get("interval", 10))
    dt = I / 60
    pump = dict(req["pump"])
    pump.setdefault("state", "running")
    infusate = req.get("infusate")

    from tci_pk import DRUG_LIBRARY
    upper = DRUG_LIBRARY[drug]["upper"]
    if CT > 5 * upper:
        raise TciError("TARGET_OUT_OF_RANGE", f"target {CT:g} is above 5 x the upper typical target", "/target/value")
    if CT > upper:
        warnings.append({"code": "TARGET_HIGH", "message": f"target {CT:g} {tunits} above upper typical {upper:g}",
                         "pointer": "/target/value"})
    if L >= I:
        raise TciError("INVALID_VALUE", "timing.latency must be less than timing.interval", "/timing/latency")
    if L > I / 2:
        warnings.append({"code": "LATENCY_LONG", "message": "latency more than half the interval",
                         "pointer": "/timing/latency"})
    if K["tPeak"] > 0 and I > K["tPeak"] * 60 / 3:
        warnings.append({"code": "INTERVAL_LONG", "message": "interval more than tPeak/3",
                         "pointer": "/timing/interval"})
    received = received_at if received_at is not None else _time.time()
    if abs(received - now) > SERVER_SKEW:
        warnings.append({"code": "CLOCK_SKEW", "message": f"now is {now - received:.1f} s from this clock",
                         "pointer": "/now"})

    H = build_history(req.get("history", []), now, base, weight, infusate, warnings)
    rate_factor = unit_factor(pump["rateUnits"], base, weight, H["concBase"])
    S0 = states_from_history(H, K)

    if pump["state"] != "running":
        warnings.append({"code": "PUMP_NOT_RUNNING", "message": f"pump.state is {pump['state']}",
                         "pointer": "/pump/state"})
    if pump["state"] == "running" and pump.get("currentRate") is not None:
        running_pump = H["runningRate"] / rate_factor
        tol = max(pump.get("rateResolution") or 0, 1e-6 * running_pump)
        if abs(pump["currentRate"] - running_pump) > tol:
            warnings.append({"code": "RATE_MISMATCH", "message": "pump.currentRate differs from history",
                             "pointer": "/pump/currentRate"})

    running = H["runningRate"] if pump["state"] == "running" else 0.0
    S1 = advance(S0, L / 60, running, K)
    pl = plan(S1, CT, site, I, K, pump, rate_factor)
    S2 = advance(S1, dt, pl["base"], K)
    fb = plan(S2, CT, site, I, K, pump, rate_factor)

    t0 = now
    t1 = t0 + L
    t2 = t1 + I
    controlled = lambda s: sum(s["e"]) if site == "effect" else sum(s["p"])
    C1 = controlled(S1)
    next_at = t2 - L
    if pl["value"] == 0 and CT > 0:
        reach = None
        if site == "effect" and C1 < CT:
            pk = peak(S1, K)
            if pk is not None and pk["ce"] >= (1 - ON_TARGET) * CT and pk["tau"] > 0:
                reach = t1 + pk["tau"] * 60
        elif C1 > CT:
            secs, beyond = decrement(S1, K, site, CT, horizon_seconds=2 * I)
            if not beyond and secs > 0:
                reach = t1 + secs
        if reach is not None and reach < t2 + I:
            next_at = max(t0, reach - L)

    if CT <= 0:
        phase = "stopped"
    elif pl["value"] == 0:
        phase = "aboveTarget" if C1 > CT else "waitingForPeak"
    elif C1 < (1 - TCI_PLASMA_SWITCH) * CT:
        phase = "loading"
    else:
        phase = "maintenance"

    C2 = controlled(S2)
    pk2 = peak(S2, K)
    reached = target_reached(S2, CT, site, I, K, pump, rate_factor)
    prediction = {
        "units": tunits,
        "peakCe": None if pk2 is None else pk2["ce"],
        "peakAt": None if pk2 is None else format_time(t2 + pk2["tau"] * 60),
        "onTarget": abs(C2 - CT) <= ON_TARGET * CT if CT > 0 else False,
        "deviation": (C2 - CT) / CT if CT > 0 else None,
        "targetReachedAt": None if reached is None else format_time(t2 + reached * 60),
    }
    if req.get("lookAhead") is not None:
        la = float(req["lookAhead"]["concentration"])
        secs, beyond = decrement(S0, K, site, la)
        prediction["lookAhead"] = {"site": site, "concentration": la, "units": tunits,
                                   "decrementSeconds": secs, "horizonSeconds": LOOKAHEAD_MAX,
                                   "beyondHorizon": beyond}

    has_inf = infusate is not None
    ml_per_min = lambda b: b / H["concBase"]
    syr = pump.get("syringeVolumeRemaining")
    if syr is not None and has_inf:
        remaining = syr["value"]
        used_lat = ml_per_min(running) * L / 60
        empty_at = None
        if used_lat >= remaining and running > 0:
            empty_at = t0 + remaining / ml_per_min(running) * 60
        elif pl["base"] > 0:
            empty_at = t1 + (remaining - used_lat) / ml_per_min(pl["base"]) * 60
        prediction["syringeEmptyAt"] = None if empty_at is None else format_time(empty_at)
        needed = (pl["base"] + fb["base"]) * dt / H["concBase"]
        if needed > remaining:
            warnings.append({"code": "SYRINGE_LOW", "message": f"segments need {needed:.2f} mL, "
                             f"{remaining:.2f} mL remain", "pointer": "/pump/syringeVolumeRemaining"})

    reported = None
    vi = pump.get("volumeInfused")
    if vi is not None:
        reported = unit_factor(vi["units"], base, weight, H["concBase"]) * vi["value"]
        tol = max(DELIVERY_TOLERANCE * H["delivered"],
                  DELIVERY_TOLERANCE_ML * H["concBase"] if has_inf else 0)
        if abs(reported - H["delivered"]) > tol:
            warnings.append({"code": "DELIVERY_MISMATCH",
                             "message": f"volumeInfused {reported:g} {base} vs history {H['delivered']:g} {base}",
                             "pointer": "/pump/volumeInfused"})

    amount = pl["base"] * dt
    rate = {"value": pl["value"], "units": pump["rateUnits"]}
    if has_inf:
        rate["mlPerHour"] = ml_per_min(pl["base"]) * 60
    rate.update(massPerMinute=pl["base"], massUnits=base, ideal=pl["ideal"], limitedBy=pl["limitedBy"])
    segment = {"holdSeconds": I, "amount": amount, "amountUnits": base}
    if has_inf:
        segment["volumeMl"] = amount / H["concBase"]
    out = {
        "apiVersion": API_VERSION,
        "requestId": req.get("requestId"),
        "drug": drug,
        "target": {"site": site, "value": CT, "units": tunits},
        "controller": {"plan": pl["plan"], "phase": phase},
        "rate": rate,
        "segment": segment,
        "fallback": {"rate": fb["value"], "units": pump["rateUnits"], "maxSeconds": I},
        "timing": {"now": now_text, "effectiveAt": format_time(t1), "holdUntil": format_time(t2),
                   "nextRequestAt": format_time(next_at), "latency": L, "interval": I},
        "state": {"units": tunits,
                  "now": {"cp": sum(S0["p"]), "ce": sum(S0["e"]), "p": S0["p"], "e": S0["e"]},
                  "effectiveAt": {"cp": sum(S1["p"]), "ce": sum(S1["e"])},
                  "holdUntil": {"cp": sum(S2["p"]), "ce": sum(S2["e"])}},
        "prediction": prediction,
        "delivered": {"fromHistory": H["delivered"], "reported": reported, "units": base},
        "model": {"drug": drug, "key": K.get("key"), "label": K.get("label"), "reference": K.get("reference"),
                  "concentrationUnits": tunits, "massUnits": base, "tPeak": K["tPeak"],
                  "parameters": K["params"]},
        "algorithm": {"name": "shafer-gregg-1992", "plasmaSwitch": TCI_PLASMA_SWITCH, "tauGridSeconds": 1},
        "warnings": warnings,
        "server": {"package": "tci_engine.py (local port of stanpumpR)", "receivedAt": format_time(received)},
    }
    for part in ("rate", "segment", "fallback", "state", "prediction", "delivered"):
        _check_finite(out[part], "/" + part)
    return out


def _check_finite(x, ptr):
    if isinstance(x, dict):
        for k, v in x.items():
            _check_finite(v, f"{ptr}/{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            _check_finite(v, f"{ptr}/{i}")
    elif isinstance(x, float) and not math.isfinite(x):
        raise TciError("INTERNAL", "non-finite number in response", ptr)


def predict_curve(S, K, rate, minutes, step_s=10.0):
    """Cp/Ce forward at a constant rate (base/min) - for the status screen's projection."""
    out = []
    t = 0.0
    while t <= minutes * 60 + 1e-9:
        out.append((t, sum(S["p"]), sum(S["e"])))
        S = advance(S, step_s / 60, rate, K)
        t += step_s
    return out
