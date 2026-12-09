"""Validate the Python port against stanpumpR's own outputs (FauxTCI golden fixtures).

fixtures/rate-cases.json: 99 request/response pairs produced by stanpumpR's
tciNextRate() (R 4.3.3, stanpumpR d99231c). Each case is replayed through
tci_engine.compute() with the model parameters from the R response injected,
so the controller arithmetic is tested on its own; then the drug models of
tci_pk.py are checked against fixtures/models.json (48 patient x drug sets),
and the classic models stanpumpR lacks (Marsh/Diprifusor, Schuttler) against
values computed from Asan Pump's own formulas (ASAN_REFERENCE below).

Fixtures: FauxTCI test/fixtures, MIT licence, Copyright (c) 2026 Steven L. Shafer.

usage: python3 test_tci_engine.py [-v]
"""
from __future__ import annotations

import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import tci_engine as E  # noqa: E402
import tci_pk as P      # noqa: E402

REL = 1e-9     # relative tolerance for doubles (port differs only in libm last bits / summation order)
ABS = 1e-12


def close(a, b, rel=REL, abs_=ABS):
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= max(abs_, rel * max(abs(a), abs(b)))
    return a == b


def ms_close(a, b, tol_ms=1):
    if a is None or b is None:
        return a is None and b is None
    return abs(E.parse_time(a) - E.parse_time(b)) * 1000 <= tol_ms + 1e-6


def check_case(case, verbose=False):
    req, exp = case["request"], case["response"]
    m = exp["model"]
    K = P.kinetics_from_parameters(m["parameters"], m["tPeak"], drug=req["drug"])
    got = E.compute(req, K, received_at=E.parse_time(req["now"]) + 0.2)
    fails = []

    def num(path, a, b, rel=REL):
        if not close(a, b, rel=rel):
            fails.append(f"{path}: got {a!r} expected {b!r}")

    def eq(path, a, b):
        if a != b:
            fails.append(f"{path}: got {a!r} expected {b!r}")

    eq("controller", got["controller"], exp["controller"])
    for k in ("value", "ideal", "massPerMinute", "mlPerHour"):
        if k in exp["rate"]:
            num("rate." + k, got["rate"].get(k), exp["rate"][k])
    eq("rate.limitedBy", list(got["rate"]["limitedBy"]), list(exp["rate"]["limitedBy"]))
    num("fallback.rate", got["fallback"]["rate"], exp["fallback"]["rate"])
    num("segment.amount", got["segment"]["amount"], exp["segment"]["amount"])
    for k in ("now", "effectiveAt", "holdUntil", "nextRequestAt"):
        if not ms_close(got["timing"][k], exp["timing"][k]):
            fails.append(f"timing.{k}: got {got['timing'][k]} expected {exp['timing'][k]}")
    for when in ("now", "effectiveAt", "holdUntil"):
        for c in ("cp", "ce"):
            num(f"state.{when}.{c}", got["state"][when][c], exp["state"][when][c], rel=1e-8)
    pe, pg = exp["prediction"], got["prediction"]
    num("prediction.peakCe", pg.get("peakCe"), pe.get("peakCe"), rel=1e-8)
    for k in ("peakAt", "targetReachedAt", "syringeEmptyAt"):
        if k in pe and not ms_close(pg.get(k), pe.get(k)):
            fails.append(f"prediction.{k}: got {pg.get(k)} expected {pe.get(k)}")
    eq("prediction.onTarget", pg["onTarget"], pe["onTarget"])
    num("prediction.deviation", pg.get("deviation"), pe.get("deviation"), rel=1e-7)
    if "lookAhead" in pe:
        la, lg = pe["lookAhead"], pg.get("lookAhead", {})
        eq("lookAhead.beyond", lg.get("beyondHorizon"), la["beyondHorizon"])
        num("lookAhead.decrementSeconds", lg.get("decrementSeconds"), la["decrementSeconds"], rel=1e-6)
    num("delivered.fromHistory", got["delivered"]["fromHistory"], exp["delivered"]["fromHistory"], rel=1e-8)
    num("delivered.reported", got["delivered"]["reported"], exp["delivered"]["reported"], rel=1e-8)
    eq("warnings", sorted(w["code"] for w in got["warnings"]), sorted(w["code"] for w in exp["warnings"]))
    return fails


def check_models(path):
    d = json.load(open(path, encoding="utf-8"))
    fails = []
    n = 0
    fn = {"propofol": P.propofol_eleveld, "remifentanil": P.remifentanil_latest,
          "sufentanil": P.sufentanil_gepts, "remimazolam": P.remimazolam_eleveld}
    for ent in d["entries"]:
        pt = ent["patient"]
        m = fn[ent["drug"]](pt["weight"], pt["height"], pt["age"], pt["sex"], ent["adjustToFFM"])
        K = P.build_kinetics(m["pk"], tpeak=m.get("tPeak"), model_ke0=m.get("model_ke0"))
        exp = ent["pk"]
        n += 1
        for k in ("v1", "v2", "v3", "cl1", "cl2", "cl3", "lambda_1", "lambda_2", "lambda_3"):
            got = K["params"][k]
            if not close(got, exp[k], rel=1e-9):
                fails.append(f"{ent['drug']} {ent['patientId']} {k}: got {got!r} expected {exp[k]!r}")
        if not close(K["ke0"], exp["ke0"], rel=1e-6):
            fails.append(f"{ent['drug']} {ent['patientId']} ke0: got {K['ke0']!r} expected {exp['ke0']!r}")
        for k, idx in (("p_coef_infusion_l1", 0), ("p_coef_infusion_l2", 1), ("p_coef_infusion_l3", 2)):
            if not close(K["pinf"][idx], exp[k], rel=1e-8):
                fails.append(f"{ent['drug']} {ent['patientId']} {k}: got {K['pinf'][idx]!r} expected {exp[k]!r}")
        if ent["tPeak"] is not None and not close(K["tPeak"], ent["tPeak"], rel=1e-6):
            fails.append(f"{ent['drug']} {ent['patientId']} tPeak: got {K['tPeak']} expected {ent['tPeak']}")
    return n, fails


def check_closed_loop(path):
    """Replay FauxTCI's closed-loop traces (controller + simulated pump, 181 steps each)."""
    d = json.load(open(path, encoding="utf-8"))
    start = E.parse_time(d["start"]) if "start" in d else E.parse_time("2026-10-11T14:00:00.000Z")
    results = []
    for tr in d["traces"]:
        sp = tr["spec"]
        m = tr["model"]
        K = P.kinetics_from_parameters(m["parameters"], m["tPeak"], drug=sp["drug"])
        history, running, fails = [], None, []
        boluses = list(sp.get("handBoluses", []))
        for st in tr["steps"]:
            t = st["nowSeconds"]
            now = start + t
            target = sp["target"]
            for ts in sp.get("targetSteps", []):
                if ts["minute"] * 60 <= t:
                    target = ts["value"]
            for b in list(boluses):
                if b["minute"] * 60 <= t:
                    history.append({"time": E.format_time(start + b["minute"] * 60), "bolus": b["amount"],
                                    "units": b["units"], "source": "manual"})
                    boluses.remove(b)
            req = {"requestId": f"cl-{tr['name']}-{st['index']}", "drug": sp["drug"], "now": E.format_time(now),
                   "patient": sp["patient"], "infusate": sp["infusate"],
                   "pump": {"rateUnits": sp["rateUnits"], "maxRate": sp["maxRate"], "minRate": sp["minRate"],
                            "rateResolution": sp["rateResolution"]},
                   "target": {"site": sp["site"], "value": target, "units": K["concentrationUnits"]},
                   "timing": {"latency": sp["latency"], "interval": sp["interval"]},
                   "history": list(history)}
            got = E.compute(req, K, received_at=now + 0.2)
            v = float(f"{got['rate']['value']:.15g}")
            if not close(v, st["rate"]["value"], rel=1e-9):
                fails.append(f"step {st['index']} rate {v} vs {st['rate']['value']}")
            if got["controller"] != st["controller"]:
                fails.append(f"step {st['index']} controller {got['controller']} vs {st['controller']}")
            if not ms_close(got["timing"]["nextRequestAt"], st["timing"]["nextRequestAt"]):
                fails.append(f"step {st['index']} nextRequestAt {got['timing']['nextRequestAt']}")
            for c in ("cp", "ce"):
                if not close(got["state"]["now"][c], st["stateNow"][c], rel=1e-6, abs_=1e-9):
                    fails.append(f"step {st['index']} stateNow.{c} {got['state']['now'][c]} vs {st['stateNow'][c]}")
            if v != running:
                history.append({"time": E.format_time(now + sp["actualLatency"]), "rate": v,
                                "units": sp["rateUnits"], "source": "tci"})
                running = v
            if fails:
                break
        results.append((tr["name"], len(tr["steps"]), fails))
    return results


# Classic models stanpumpR does not carry. Reference values are computed from
# the formulas printed in Asan Pump 2.1.5 Setting/*.ini (with Marsh's k12 0.112)
# and agree with Miller 10e Tables 23.4/23.6 and Noh 3rd ed. p.356; tPeak is the
# exact bolus effect-site peak. (V in L, CL in L/min, ke0 /min, tPeak min.)
ASAN_REFERENCE = [
    ("propofol:marsh-diprifusor", (70, 170, 50, "male"),
     dict(v1=15.960, v2=32.500, v3=202.644, cl1=1.8992, cl2=1.7875, cl3=0.6687, ke0=0.26, tPeak=3.920)),
    ("propofol:marsh-diprifusor", (60, 160, 35, "female"),
     dict(v1=13.680, v2=27.858, v3=173.695, cl1=1.6279, cl2=1.5322, cl3=0.5732, ke0=0.26, tPeak=3.920)),
    ("propofol:marsh", (70, 170, 50, "male"),
     dict(v1=15.960, v2=32.500, v3=202.644, cl1=1.8992, cl2=1.7875, cl3=0.6687, ke0=1.21, tPeak=1.608)),
    ("remimazolam:schuttler", (70, 170, 50, "male"),
     dict(v1=4.3867, v2=14.5, v3=15.5, cl1=1.14, cl2=1.04, cl3=0.19, ke0=0.27, tPeak=2.707)),
    ("remimazolam:schuttler", (60, 160, 35, "female"),
     dict(v1=3.7600, v2=14.5, v3=15.5, cl1=1.14, cl2=1.04, cl3=0.19, ke0=0.27, tPeak=2.478)),
]


def check_asan_models():
    fails, bad = [], set()
    for key, pt, ref in ASAN_REFERENCE:
        K = P.resolve_model(key, *pt)
        got = dict(K["params"], tPeak=K["tPeak"])
        for name, want in ref.items():
            if abs(got[name] - want) > 6e-4 * max(1.0, abs(want)):
                fails.append(f"{key} {pt} {name}: {got[name]:.5f} vs {want}")
                bad.add((key, pt))
    return len(ASAN_REFERENCE), len(bad), fails


def main():
    verbose = "-v" in sys.argv
    rc = json.load(open(os.path.join(HERE, "fixtures", "rate-cases.json"), encoding="utf-8"))
    total_fail = 0
    for case in rc["cases"]:
        fails = check_case(case, verbose)
        if fails:
            total_fail += 1
            print(f"FAIL {case['name']}")
            for f in fails[:8]:
                print("   ", f)
        elif verbose:
            print(f"ok   {case['name']}")
    print(f"rate cases: {len(rc['cases']) - total_fail}/{len(rc['cases'])} match stanpumpR")
    n, mf = check_models(os.path.join(HERE, "fixtures", "models.json"))
    for f in mf[:20]:
        print("FAIL model", f)
    print(f"models: {n - len(set(f.split(':')[0] for f in mf))}/{n} entries match stanpumpR")
    cl = check_closed_loop(os.path.join(HERE, "fixtures", "closed-loop.json"))
    for name, n_steps, f in cl:
        print(("ok   " if not f else "FAIL ") + f"closed loop {name} ({n_steps} steps)" + ("" if not f else f": {f[:3]}"))
    na, nbad, af = check_asan_models()
    for f in af:
        print("FAIL asan", f)
    print(f"Asan Pump models: {na - nbad}/{na} reference sets match")
    ok = total_fail == 0 and not mf and all(not f for _, _, f in cl) and not af
    print("ALL OK" if ok else "FAILURES")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
