"""PK/PD simulator calculations behind pkpd.html (POST /api/simulate and /api/plan).

BENCH / WATER ONLY. Educational what-if curves; not validated for clinical use.

Read-only by construction: this module imports the models (tci_pk), the closed-form engine
(tci_engine) and the BIS models (tci_pd), and nothing that knows about a pump, a serial port
or the controller's state. A request describes a patient, a model and a dosing plan; the
answer is the predicted curves. The browser page does no pharmacokinetics of its own.

The layout (drug tabs, dosing modes, model A/B overlay, BIS panel, Rate Solver, Combined
view) and the Rate Solver's three algorithms follow the author's own "TIVA PK Simulator
v3.4" (github.com/slrmwm/Anesthesia-PKPD-Common-drug, (c) 2026 Juseok Oh; its header reads
"Created with Perplexity Computer"; reused here by the author). Its numerical engine and its BIS
formulas were not carried over: every curve here comes from tci_pk / tci_pd.

Two differences from that page, both because this is one syringe pump:
  - a bolus given "by the pump" runs at a bolus rate (mL/hr) for bolus/rate minutes, and the
    maintenance infusion starts when the bolus ends (the pump cannot do both at once);
  - infusion rates above the pump's ceiling (--max-rate, 438 mL/hr by default) are refused.

Units: minutes, litres, base mass (mg for ug/mL drugs, mcg for ng/mL drugs), as tci_pk.
"""
from __future__ import annotations

import math

import tci_engine as E
import tci_pd as PD
import tci_pk as P

MAX_MINUTES = 720.0
MAX_STEPS = 24
TCI_INTERVAL_S = 10.0          # the controller's rate cycle (--interval)
REL_EPS = 0.002                # loading dose: 0.2 % above target counts as "no overshoot"
SCHEDULE_HORIZON = 360.0
SCHEDULE_PRESETS = {"std": [0, 15, 30, 60, 120, 180, 240, 300], "hour": [0, 60, 120, 180, 240, 300]}
BOLUS_MAX = {"propofol": 300.0, "remifentanil": 200.0, "remimazolam": 30.0, "sufentanil": 50.0}
RATE_MASS = ("mL", "mg", "mcg")


class SimError(ValueError):
    """A request the simulator refuses (shown to the user as is)."""


def _num(x, name, lo=None, hi=None, allow_none=False):
    if x is None or x == "":
        if allow_none:
            return None
        raise SimError(f"{name}: 값이 필요합니다")
    try:
        v = float(x)
    except (TypeError, ValueError):
        raise SimError(f"{name}: 숫자가 아닙니다") from None
    if not math.isfinite(v):
        raise SimError(f"{name}: 숫자가 아닙니다")
    if lo is not None and v < lo:
        raise SimError(f"{name}: {lo:g} 이상이어야 합니다")
    if hi is not None and v > hi:
        raise SimError(f"{name}: {hi:g} 이하여야 합니다")
    return v


def _sig(x, n=5):
    """Round for the page. Sums of exponentials leave 1e-15-sized residue where the true value is 0."""
    if x is None:
        return None
    return 0.0 if abs(x) < 1e-9 else float(f"{x:.{n}g}")


# --------------------------------------------------------------- request -> model
def _patient(req):
    p = req.get("patient") or {}
    out = {"age": _num(p.get("age"), "Age", 0, 120), "weight": _num(p.get("weight"), "Weight", 1, 300),
           "height": _num(p.get("height"), "Height", 30, 250), "sex": p.get("sex")}
    if out["sex"] not in ("male", "female"):
        raise SimError("Sex: male 또는 female")
    return out


def _kinetics(key, pt, opioids):
    if key not in P.MODELS:
        raise SimError(f"PK model {key!r} 없음")
    try:
        return P.resolve_model(key, pt["weight"], pt["height"], pt["age"], pt["sex"],
                               opioids=bool(opioids) and key in P.OPIOID_MODELS)
    except (ValueError, ZeroDivisionError, OverflowError) as e:
        raise SimError(f"{key}: 이 환자 값으로는 모델을 만들 수 없습니다 ({e})") from None


def _pd_for(K, pt, opioids, want="auto"):
    if want in (None, "", "none"):
        return None
    keys = PD.pairs(K["key"])
    if want == "auto":
        if not keys:
            return None
        want = keys[0]
    elif want not in keys:
        raise SimError(f"PD model {want!r}은 {K['key']}와 함께 쓸 수 없습니다")
    return PD.build(want, K, pt, opioids=bool(opioids) and K["key"] in P.OPIOID_MODELS)


def _setup(req):
    if not isinstance(req, dict):
        raise SimError("요청 형식이 잘못되었습니다")
    pt = _patient(req)
    opioids = bool(req.get("opioids"))
    K = _kinetics(req.get("model"), pt, opioids)
    conc = _num(req.get("conc"), "Syringe conc", 0.001, 10000)      # base mass per mL
    return pt, opioids, K, conc


def _rate_units(units, name):
    parts = str(units or "").split("/")
    ok = (len(parts) in (2, 3) and parts[0] in RATE_MASS and parts[-1] in ("hr", "min")
          and (len(parts) == 2 or (parts[1] == "kg" and parts[0] != "mL")))
    if not ok:
        raise SimError(f"{name}: 단위 {units!r}를 모릅니다 (예: mL/hr, mg/kg/hr, mcg/kg/min)")
    return str(units)


def _amount_units(units, name):
    if units not in ("mg", "mcg", "mg/kg", "mcg/kg", "mL"):
        raise SimError(f"{name}: 단위 {units!r}를 모릅니다 (mg, mcg, mg/kg, mcg/kg, mL)")
    return units


def _rate_views(rate, K, pt, conc):
    """One infusion rate (base mass per minute) in the units people read."""
    if K["concentrationUnits"] == "ng/mL":
        per_kg, units = rate / pt["weight"], "mcg/kg/min"
    else:
        per_kg, units = rate * 60.0 / pt["weight"], "mg/kg/hr"
    return {"base": _sig(rate, 6), "mlH": _sig(rate * 60.0 / conc, 5), "perKg": _sig(per_kg, 5), "perKgUnits": units}


# --------------------------------------------------------------- curves
def curve(coef, lam, pieces, boluses, times, shift=0.0):
    """Values at `times` (ascending minutes) of a linear system with unit-bolus response
    sum(coef[i] exp(-lam[i] t)), for an input of infusion pieces (start, end, rate) and
    boluses (time, amount). `shift` delays the whole input (the BIS delay). Exact for a
    piecewise-constant input: the state is carried from one mark to the next in closed form."""
    n = len(lam)
    inf = [coef[i] / lam[i] if lam[i] > 0 else 0.0 for i in range(n)]
    pcs = sorted((s + shift, e + shift, r) for s, e, r in pieces if e > s and r != 0)
    bol = sorted((t + shift, a) for t, a in boluses if a != 0)
    want = set(times)
    marks = sorted(want | {x for p in pcs for x in p[:2]} | {t for t, _ in bol})
    state = [0.0] * n
    out = {}
    ip = ib = 0
    prev = marks[0] if marks else 0.0
    for m in marks:
        dt = m - prev
        if dt > 0:
            while ip < len(pcs) and pcs[ip][1] <= prev:
                ip += 1
            r = pcs[ip][2] if ip < len(pcs) and pcs[ip][0] <= prev else 0.0
            for i in range(n):
                if lam[i] > 0:
                    d = math.exp(-lam[i] * dt)
                    state[i] = state[i] * d + inf[i] * r * (1 - d)
                else:
                    state[i] += coef[i] * r * dt
        while ib < len(bol) and bol[ib][0] <= m:
            for i in range(n):
                state[i] += coef[i] * bol[ib][1]
            ib += 1
        if m in want:
            out[m] = sum(state)
        prev = m
    return [out[t] for t in times]


def _grid(minutes):
    n = int(min(1440, max(300, round(minutes * 10))))
    return [minutes * k / n for k in range(n + 1)]


def _curves_for(K, pd, pieces, boluses, times):
    cp = curve(K["pbolus"], K["lambda3"], pieces, boluses, times)
    ce = curve(K["ebolus"], K["lambda4"], pieces, boluses, times) if K["ke0"] > 0 else None
    out = {"cp": cp, "ce": ce, "pd": None}
    if pd:
        lag = pd["lagS"] / 60.0
        s, met = pd["site"], pd["met"]
        ce_pd = curve(s["coef"], s["rate"], pieces, boluses, times)
        ce_lag = curve(s["coef"], s["rate"], pieces, boluses, times, shift=lag)
        ca = curve(met["coef"], met["rate"], pieces, boluses, times) if met else None
        ca_lag = curve(met["coef"], met["rate"], pieces, boluses, times, shift=lag) if met else [0.0] * len(times)
        out["pd"] = {"bis": [pd["bis"](a, b) for a, b in zip(ce_lag, ca_lag)], "ce": ce_pd, "ca": ca}
    return out


def _key_values(times, c, K, final_rate):
    def at(series, t):
        if series is None or times[-1] < t:
            return None
        k = min(range(len(times)), key=lambda i: abs(times[i] - t))
        return series[k]

    def peak(series):
        if series is None:
            return None, None
        k = max(range(len(series)), key=lambda i: series[i])
        return series[k], times[k]

    pcp, pcpt = peak(c["cp"])
    pce, pcet = peak(c["ce"])
    kv = {"cp5": _sig(at(c["cp"], 5.0)), "ce5": _sig(at(c["ce"], 5.0)),
          "peakCp": _sig(pcp), "peakCpT": _sig(pcpt, 4), "peakCe": _sig(pce), "peakCeT": _sig(pcet, 4),
          "endCp": _sig(c["cp"][-1]), "endCe": _sig(c["ce"][-1]) if c["ce"] else None,
          "css": _sig(final_rate / K["params"]["cl1"]) if final_rate > 0 else None}
    if c["pd"]:
        b = c["pd"]["bis"]
        k = min(range(len(b)), key=lambda i: b[i])
        kv.update(bisMin=_sig(b[k], 4), bisMinT=_sig(times[k], 4), bisEnd=_sig(b[-1], 4), bis5=_sig(at(b, 5.0), 4))
    return kv


def _model_json(K):
    pr = K["params"]
    return {"key": K["key"], "label": K["label"], "group": K["group"], "reference": K["reference"],
            "ke0": _sig(K["ke0"], 6), "tPeak": _sig(K["tPeak"], 4), "opioids": K.get("opioids", False),
            "params": {k: _sig(pr[k], 6) for k in ("v1", "v2", "v3", "cl1", "cl2", "cl3", "k10", "k12", "k13", "k21", "k31")}}


def _curve_json(K, pd, c, times, final_rate):
    out = _model_json(K)
    out["cp"] = [_sig(v) for v in c["cp"]]
    out["ce"] = [_sig(v) for v in c["ce"]] if c["ce"] else None
    out["keyValues"] = _key_values(times, c, K, final_rate)
    if pd:
        out["pd"] = dict(PD.summary(pd), bis=[_sig(v, 4) for v in c["pd"]["bis"]],
                         ce=[_sig(v) for v in c["pd"]["ce"]],
                         ca=[_sig(v) for v in c["pd"]["ca"]] if c["pd"]["ca"] else None)
    else:
        out["pd"] = None
    return out


# --------------------------------------------------------------- dosing
def _bolus(b, K, pt, conc, max_rate_ml_h, name="Bolus"):
    """A bolus request -> (amount, rate base/min or None, duration min)."""
    if not b:
        return 0.0, None, 0.0
    amount = _num(b.get("amount"), name, 0, 1e6) * E.unit_factor(_amount_units(b.get("units"), name),
                                                                 K["massUnits"], pt["weight"], conc)
    ml_h = _num(b.get("rateMlH"), "Bolus rate", 0.01, max_rate_ml_h, allow_none=True)
    if amount <= 0:
        return 0.0, None, 0.0
    if ml_h is None:
        return amount, None, 0.0                       # by hand: all at once
    rate = ml_h * conc / 60.0
    return amount, rate, amount / rate


def _manual(req, K, pt, conc, minutes, max_rate_ml_h):
    amount, brate, bdur = _bolus(req.get("bolus"), K, pt, conc, max_rate_ml_h)
    pieces, boluses, notes = [], [], []
    if amount > 0 and brate is None:
        boluses.append((0.0, amount))
    elif amount > 0:
        pieces.append((0.0, min(bdur, minutes), brate))
        if bdur > minutes:
            notes.append(f"bolus가 표시 시간({minutes:g}분) 안에 끝나지 않습니다 ({bdur:.1f}분)")
    steps = req.get("steps") or []
    if not isinstance(steps, list) or len(steps) > MAX_STEPS:
        raise SimError(f"속도 단계는 {MAX_STEPS}개까지입니다")
    rows = []
    for i, s in enumerate(steps):
        t = _num(s.get("t"), f"단계 {i + 1} 시각", 0, MAX_MINUTES)
        rate = _num(s.get("rate"), f"단계 {i + 1} 속도", 0, 1e6)
        rate *= E.unit_factor(_rate_units(s.get("units"), f"단계 {i + 1}"), K["massUnits"], pt["weight"], conc)
        ml_h = rate * 60.0 / conc
        if ml_h > max_rate_ml_h + 1e-9:
            raise SimError(f"단계 {i + 1}: {ml_h:.1f} mL/hr는 펌프 상한 {max_rate_ml_h:g} mL/hr를 넘습니다")
        rows.append((t, rate))
    rows.sort(key=lambda r: r[0])
    for a, b in zip(rows, rows[1:]):
        if a[0] == b[0]:
            raise SimError("같은 시각에 속도 단계가 두 개 있습니다")
    stop = _num(req.get("stop"), "Stop", 0, MAX_MINUTES, allow_none=True)
    end_all = minutes if stop is None else min(stop, minutes)
    for i, (t, rate) in enumerate(rows):
        start = max(t, bdur)                            # the pump is busy with the bolus until then
        end = min(rows[i + 1][0] if i + 1 < len(rows) else end_all, end_all)
        if rate > 0 and end > start:
            pieces.append((start, end, rate))
    if bdur > 0 and rows and rows[0][0] < bdur:
        notes.append(f"펌프 한 대이므로 유지 주입은 bolus가 끝나는 {bdur * 60:.0f}초 뒤에 시작합니다")
    return pieces, boluses, bdur, notes


def _tci(req, K, pt, conc, minutes, max_rate_ml_h, rate_floor):
    spec = req.get("tci") or {}
    site = spec.get("site", "effect")
    if site not in ("effect", "plasma"):
        raise SimError("Inf.Regimen: effect 또는 plasma")
    if site == "effect" and not K["ke0"] > 0:
        raise SimError("이 모델에는 ke0가 없어 effect-site TCI를 할 수 없습니다")
    upper = P.DRUG_LIBRARY[K["drug"]]["upper"]
    targets = spec.get("targets") or []
    if not isinstance(targets, list) or not targets or len(targets) > MAX_STEPS:
        raise SimError(f"목표는 1–{MAX_STEPS}개")
    rows = sorted((_num(x.get("t"), "목표 시각", 0, MAX_MINUTES), _num(x.get("value"), "Target", 0, 5 * upper))
                  for x in targets)
    dt = TCI_INTERVAL_S / 60.0
    cap = max_rate_ml_h * conc / 60.0
    S = {"p": [0.0] * 3, "e": [0.0] * 4}
    pieces = []
    n = int(math.ceil(minutes / dt - 1e-9))
    capped = False
    for i in range(n):
        t = i * dt
        ct = 0.0
        for tt, v in rows:
            if tt <= t + 1e-9:
                ct = v
        rate, _ = E.tci_rate(S["p"], S["e"], ct, site, dt, K)
        if rate * sum(K["pinf"]) <= 1e-6 * ct:
            rate = 0.0
        if rate > cap:
            rate, capped = cap, True
        if rate_floor is not None and rate > 0:
            rate = rate_floor(rate * 60.0 / conc) * conc / 60.0
        S = E.advance(S, dt, rate, K)
        end = min(t + dt, minutes)
        if rate > 0 and end > t:
            if pieces and abs(pieces[-1][2] - rate) <= 1e-12 * rate and abs(pieces[-1][1] - t) < 1e-9:
                pieces[-1] = (pieces[-1][0], end, rate)
            else:
                pieces.append((t, end, rate))
    notes = [f"TCI 계산: 제어기와 같은 식(tci_engine.tci_rate)을 {TCI_INTERVAL_S:g}초마다 적용한 이상적인 펌프 "
             "(TVI 보정·통신 지연·Cp_max 없음)"]
    if capped:
        notes.append(f"속도가 펌프 상한 {max_rate_ml_h:g} mL/hr에 걸린 구간이 있습니다")
    return pieces, [], 0.0, notes, {"site": site, "targets": [{"t": t, "value": v} for t, v in rows]}


def simulate(req, max_rate_ml_h=438.0, rate_floor=None):
    """POST /api/simulate. See pkpd.html for the request the page builds."""
    pt, opioids, K, conc = _setup(req)
    minutes = _num(req.get("minutes", 60), "Time range", 1, MAX_MINUTES)
    mode = req.get("mode", "manual")
    tci = None
    if mode == "tci":
        pieces, boluses, bdur, notes, tci = _tci(req, K, pt, conc, minutes, max_rate_ml_h, rate_floor)
    elif mode == "manual":
        pieces, boluses, bdur, notes = _manual(req, K, pt, conc, minutes, max_rate_ml_h)
    else:
        raise SimError("mode: manual 또는 tci")
    times = _grid(minutes)
    final_rate = next((r for s, e, r in sorted(pieces, reverse=True) if e >= minutes - 1e-9), 0.0)
    models = [(K, _pd_for(K, pt, opioids, req.get("pd", "auto")))]
    cmp_key = req.get("compare")
    if cmp_key:
        K2 = _kinetics(cmp_key, pt, opioids)
        if K2["drug"] != K["drug"]:
            raise SimError(f"비교 모델 {cmp_key}은 {K['drug']}용이 아닙니다")
        models.append((K2, _pd_for(K2, pt, opioids, "auto")))
    curves = [_curve_json(k, pd, _curves_for(k, pd, pieces, boluses, times), times, final_rate) for k, pd in models]
    mass = sum(r * (e - s) for s, e, r in pieces) + sum(a for _, a in boluses)
    return {"ok": True, "drug": K["drug"], "units": K["concentrationUnits"], "massUnits": K["massUnits"],
            "patient": pt, "opioids": opioids, "conc": conc, "minutes": minutes, "mode": mode, "tci": tci,
            "t": [_sig(t, 6) for t in times], "curves": curves,
            "dosing": {"pieces": [[_sig(s, 6), _sig(e, 6), _sig(r, 6), _sig(r * 60.0 / conc, 5)] for s, e, r in pieces],
                       "boluses": [[_sig(t, 6), _sig(a, 6)] for t, a in boluses],
                       "bolusMin": _sig(bdur, 5), "totalMass": _sig(mass, 6), "totalMl": _sig(mass / conc, 6),
                       "notes": notes}}


# --------------------------------------------------------------- Rate Solver
def _responses(K, basis):
    site = "effect" if basis == "ce" else "plasma"
    if site == "effect" and not K["ke0"] > 0:
        raise SimError("이 모델에는 ke0가 없어 Ce 기준으로 풀 수 없습니다")
    coef, lam = (K["ebolus"], K["lambda4"]) if site == "effect" else (K["pbolus"], K["lambda3"])

    def unit_step(tau):                  # response to a unit infusion rate running since tau minutes
        return E.step_conc(K, site, tau) if tau > 0 else 0.0

    def unit_bolus(tau):
        return sum(c * math.exp(-l * tau) for c, l in zip(coef, lam)) if tau >= 0 else 0.0

    return unit_step, unit_bolus


def _bolus_curve(amount, brate, U, G):
    """Concentration from a bolus alone, and when it ends."""
    if amount <= 0:
        return (lambda t: 0.0), 0.0
    if brate is None:
        return (lambda t: amount * G(t)), 0.0
    d = amount / brate
    return (lambda t: brate * (U(t) - U(t - d))), d


def _solve_rate(spec, K, pt, conc, target, U, G, brate_of, max_rate_ml_h):
    amount, brate, _ = _bolus(spec.get("bolus"), K, pt, conc, max_rate_ml_h)
    if amount > 0:
        brate = brate_of
    B, d = _bolus_curve(amount, brate, U, G)
    at = spec.get("at", "css")
    if at == "css":
        rate, status = target * K["params"]["cl1"], "ok"
        got = target
    else:
        t = _num(at, "도달 시각", 0.1, MAX_MINUTES)
        u = U(t - d)
        if not u > 0:
            raise SimError(f"도달 시각은 bolus가 끝난 뒤({d:.1f}분 이후)여야 합니다")
        rate = (target - B(t)) / u
        status = "ok"
        if rate < 0:
            rate, status = 0.0, "bolus-alone-above"
        got = B(t) + rate * u
    return {"kind": "rate", "status": status, "at": at, "bolus": _sig(amount, 6), "bolusMin": _sig(d, 5),
            "rate": _rate_views(rate, K, pt, conc), "value": _sig(got),
            "apply": {"bolus": ({"amount": _sig(amount, 6), "units": K["massUnits"]} if amount > 0 else None),
                      "steps": [{"t": 0, "rate": _sig(rate, 6), "units": f"{K['massUnits']}/min"}]}}


def _solve_loading(spec, K, pt, conc, target, U, G, brate, max_rate_ml_h):
    t_hold = _num(spec.get("tHold", 60), "유지 확인 시각", 1, MAX_MINUTES)
    bmax = _num(spec.get("bolusMax"), "Bolus 상한", 0.001, 1e6, allow_none=True) or BOLUS_MAX[K["drug"]]
    n = int(min(1440, max(600, round(t_hold * 10))))
    grid = [t_hold * i / n for i in range(n + 1)]
    eps = target * REL_EPS

    def state(b):
        B, d = _bolus_curve(b, brate, U, G)
        u = U(t_hold - d)
        rate = max(0.0, (target - B(t_hold)) / u) if u > 0 else 0.0
        c = [B(t) + rate * U(t - d) for t in grid]
        k = max(range(n + 1), key=lambda i: c[i])
        peak, peak_t = c[k], grid[k]
        reach = next((grid[i] for i in range(n + 1) if c[i] >= 0.95 * target), None)
        dip, dip_t = c[n], t_hold
        if peak_t < t_hold * 0.5:
            j = min(range(k, n + 1), key=lambda i: c[i])
            dip, dip_t = c[j], grid[j]
        return {"bolus": b, "bolusMin": d, "rate": rate, "peak": peak, "peakT": peak_t, "over": peak - target,
                "tReach": reach, "dip": dip, "dipT": dip_t, "hold": c[n]}

    top = state(bmax)
    if top["over"] <= eps:
        best, status = top, "bolus-ceiling"
    else:
        lo, hi = 0.0, bmax
        for _ in range(40):
            if hi - lo <= 1e-4:
                break
            mid = (lo + hi) / 2
            if state(mid)["over"] <= eps:
                lo = mid
            else:
                hi = mid
        best, status = state(lo), ("no-bolus" if lo < 1e-3 else "ok")
    b = best["bolus"]
    ml_h = best["rate"] * 60.0 / conc
    if ml_h > max_rate_ml_h + 1e-9:
        raise SimError(f"유지 속도 {ml_h:.1f} mL/hr가 펌프 상한 {max_rate_ml_h:g} mL/hr를 넘습니다")
    return {"kind": "loading", "status": status, "tHold": t_hold, "bolus": _sig(b, 5),
            "bolusPerKg": _sig(b / pt["weight"], 4), "bolusMl": _sig(b / conc, 4), "bolusMin": _sig(best["bolusMin"], 4),
            "bolusMax": bmax, "rate": _rate_views(best["rate"], K, pt, conc),
            "peak": _sig(best["peak"]), "peakT": _sig(best["peakT"], 4), "tReach": _sig(best["tReach"], 4),
            "dip": _sig(best["dip"]), "dipT": _sig(best["dipT"], 4), "hold": _sig(best["hold"]),
            "apply": {"bolus": ({"amount": _sig(b, 5), "units": K["massUnits"]} if b > 0 else None),
                      "steps": [{"t": 0, "rate": _sig(best["rate"], 6), "units": f"{K['massUnits']}/min"}]}}


def _solve_schedule(spec, K, pt, conc, target, U, G, brate_of, max_rate_ml_h):
    times = spec.get("times") or SCHEDULE_PRESETS.get(spec.get("preset", "std"))
    if not isinstance(times, list) or not times or len(times) > MAX_STEPS:
        raise SimError("schedule: preset std 또는 hour, 또는 times 목록")
    times = sorted({_num(t, "단계 시각", 0, MAX_MINUTES) for t in times})
    horizon = _num(spec.get("horizon", SCHEDULE_HORIZON), "Horizon", 1, MAX_MINUTES)
    times = [t for t in times if t < horizon]
    if not times or times[0] != 0:
        raise SimError("schedule의 첫 단계는 0분이어야 합니다")
    amount, brate, _ = _bolus(spec.get("bolus"), K, pt, conc, max_rate_ml_h)
    if amount > 0:
        brate = brate_of
    B, d = _bolus_curve(amount, brate, U, G)
    steps = []                                        # (start, rate)

    def traj(t):
        c, prev = B(t), 0.0
        for s, r in steps:
            c += (r - prev) * U(t - s)
            prev = r
        return c

    for k, T in enumerate(times):
        t_end = times[k + 1] if k + 1 < len(times) else horizon
        start = max(T, d)
        u = U(t_end - start)
        if not u > 1e-12:
            raise SimError(f"{T:g}분 단계가 bolus({d:.1f}분) 안에 들어 있어 풀 수 없습니다")
        prev = steps[-1][1] if steps else 0.0
        steps.append((start, max(0.0, prev + (target - traj(t_end)) / u)))
    n = 1440
    grid = [horizon * i / n for i in range(n + 1)]
    c = [traj(t) for t in grid]
    i0 = next((i for i in range(n + 1) if c[i] >= 0.95 * target), 0)
    j = min(range(i0, n + 1), key=lambda i: c[i])
    mx = max(c[i0:])
    rises = sum(1 for a, b in zip(steps, steps[1:]) if b[1] > a[1] + 1e-9)
    for s, r in steps:
        if r * 60.0 / conc > max_rate_ml_h + 1e-9:
            raise SimError(f"{s:g}분 단계의 속도 {r * 60.0 / conc:.1f} mL/hr가 펌프 상한 {max_rate_ml_h:g} mL/hr를 넘습니다")
    return {"kind": "schedule", "status": "ok", "horizon": horizon, "bolus": _sig(amount, 6), "bolusMin": _sig(d, 5),
            "steps": [dict(_rate_views(r, K, pt, conc), t=_sig(s, 5)) for s, r in steps],
            "min": _sig(c[j]), "minT": _sig(grid[j], 4), "max": _sig(mx), "reach": _sig(grid[i0], 4), "rises": rises,
            "apply": {"bolus": ({"amount": _sig(amount, 6), "units": K["massUnits"]} if amount > 0 else None),
                      "steps": [{"t": _sig(s, 6), "rate": _sig(r, 6), "units": f"{K['massUnits']}/min"} for s, r in steps]}}


def solve(req, max_rate_ml_h=438.0):
    """POST /api/plan: the Rate Solver. kind = rate | loading | schedule."""
    pt, opioids, K, conc = _setup(req)
    basis = req.get("basis", "ce")
    if basis not in ("ce", "cp"):
        raise SimError("basis: ce 또는 cp")
    upper = P.DRUG_LIBRARY[K["drug"]]["upper"]
    target = _num(req.get("target"), "Target", upper * 1e-3, 5 * upper)
    U, G = _responses(K, basis)
    ml_h = _num(req.get("bolusRateMlH"), "Bolus rate", 0.01, max_rate_ml_h, allow_none=True)
    brate = None if ml_h is None else ml_h * conc / 60.0
    kind = req.get("kind")
    fn = {"rate": _solve_rate, "loading": _solve_loading, "schedule": _solve_schedule}.get(kind)
    if fn is None:
        raise SimError("kind: rate, loading 또는 schedule")
    out = fn(req.get(kind) or {}, K, pt, conc, target, U, G, brate, max_rate_ml_h)
    out.update(ok=True, drug=K["drug"], units=K["concentrationUnits"], massUnits=K["massUnits"], basis=basis,
               target=target, model=_model_json(K), bolusRateMlH=ml_h)
    if out.get("apply") and out["apply"].get("bolus"):
        out["apply"]["bolus"]["rateMlH"] = ml_h
    return out
