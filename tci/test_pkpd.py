"""Checks for the PK/PD additions: the paper-form remimazolam model, predicted BIS (tci_pd),
the simulator and Rate Solver (tci_pkpd), their HTTP endpoints and the two pages.

No hardware and no network: the HTTP part starts tci_as50.py --sim on a free local port.

What is checked, and against what:
  1. remimazolam:eleveld-paper against the numbers printed in Eleveld 2025 (Br J Anaesth
     135:206, PMID 40312166): the simplified TCI equations of p. 211 and Table 1; the female,
     age and opioid factors; tPeak about 2.4 min from ke0 0.298 (the paper says "about 2.5").
     remimazolam:eleveld (stanpumpR's fat-free-mass variant) must be unchanged.
  2. remimazolam:zhou against Zhou 2020 Tables 2-3 (J Clin Anesth 66:109899, PMID 32585566)
     and against an independent copy of the same numbers written out here.
  3. tci_pd: Eleveld 2018 propofol BIS (Table 3: Ce50 3.08, ke0 0.146, baseline 93.0, gamma
     1.89 / 1.47, delay 15 + exp(0.0517 age) s) and Eleveld 2025 remimazolam BIS (Table 1);
     the closed forms (history_conc, the six-exponential CNS7054 response) against a
     fourth-order Runge-Kutta integration of the differential equations.
  4. tci_pkpd: the curves against tci_engine's own state propagation; the Rate Solver's
     answers by simulating them (the solved rate reaches the target, the loading dose does
     not overshoot by more than 0.2 %, the schedule returns to target at every block end).
  5. The simulator cannot touch a pump: tci_pkpd imports nothing of the controller, and a run
     of /api/simulate and /api/plan leaves the pump's state and history as they were.
  6. status.html and pkpd.html name no outside address (no http(s) URL, no @import/url()).

usage: python3 test_pkpd.py [-v] [--no-http]
"""
from __future__ import annotations

import ast
import json
import math
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import tci_engine as E   # noqa: E402
import tci_pd as PD      # noqa: E402
import tci_pk as P       # noqa: E402
import tci_pkpd as SIM   # noqa: E402

VERBOSE = "-v" in sys.argv
FAILS = []
N = [0]


def check(name, cond, detail=""):
    N[0] += 1
    if not cond:
        FAILS.append(f"{name}: {detail}")
        print(f"FAIL {name} {detail}")
    elif VERBOSE:
        print(f"ok   {name} {detail}")


def near(a, b, rel=1e-9, abs_=1e-12):
    return abs(a - b) <= max(abs_, rel * max(abs(a), abs(b)))


REF = (70, 170, 35, "male")


# --------------------------------------------------------------- 1. the paper-form model
def test_paper_model():
    K = P.resolve_model("remimazolam:eleveld-paper", *REF)
    pr = K["params"]
    # simplified TCI equations, p. 211 (the reference individual: every factor is 1)
    want = dict(v1=4.30730, v2=12.2994, v3=18.6411, cl1=1.11977, cl2=1.45260, cl3=0.297838)
    for k, v in want.items():
        check(f"paper {k} at reference", near(pr[k], v, 1e-12), f"{pr[k]} vs {v}")
    # Table 1 (three significant figures)
    for k, v in dict(v1=4.31, v2=12.3, v3=18.6, cl1=1.12, cl2=1.45, cl3=0.298).items():
        check(f"paper {k} rounds to Table 1", float(f"{pr[k]:.3g}") == v, f"{pr[k]:.3g} vs {v}")
    check("paper ke0", near(K["ke0"], 0.298269, 1e-9), str(K["ke0"]))
    check("paper tPeak 2.3-2.5 min", 2.3 < K["tPeak"] < 2.5, f"{K['tPeak']:.3f}")

    F = P.resolve_model("remimazolam:eleveld-paper", 70, 170, 35, "female")["params"]
    check("female CL x exp(0.162802)", near(F["cl1"] / pr["cl1"], math.exp(0.162802), 1e-12))
    check("female V3 x exp(0.287037)", near(F["v3"] / pr["v3"], math.exp(0.287037), 1e-12))
    check("female Q3 follows V3^0.75", near(F["cl3"] / pr["cl3"], math.exp(0.287037) ** 0.75, 1e-12))
    check("female V1, V2, Q2 unchanged", all(near(F[k], pr[k]) for k in ("v1", "v2", "cl2")))

    A = P.resolve_model("remimazolam:eleveld-paper", 70, 170, 75, "male")["params"]
    check("age on V3 only", near(A["v3"] / pr["v3"], math.exp(0.00730817 * 40), 1e-12)
          and all(near(A[k], pr[k]) for k in ("v1", "v2", "cl1", "cl2")))

    W = P.resolve_model("remimazolam:eleveld-paper", 105, 170, 35, "male")["params"]
    check("volumes by WGT/70", all(near(W[k] / pr[k], 1.5, 1e-12) for k in ("v1", "v2", "v3")))
    check("clearances by (WGT/70)^0.75", all(near(W[k] / pr[k], 1.5 ** 0.75, 1e-12) for k in ("cl1", "cl2", "cl3")))
    H = P.resolve_model("remimazolam:eleveld-paper", 70, 150, 35, "male")["params"]
    check("height is not a covariate of the paper model", all(near(H[k], pr[k]) for k in pr))

    O = P.resolve_model("remimazolam:eleveld-paper", *REF, opioids=True)
    check("opioids: CL x exp(-0.139340)", near(O["params"]["cl1"] / pr["cl1"], math.exp(-0.139340), 1e-12))
    check("opioids: nothing else moves", all(near(O["params"][k], pr[k]) for k in ("v1", "v2", "v3", "cl2", "cl3")))
    check("opioids flag recorded", O["opioids"] is True and K["opioids"] is False and "opioids present" in O["reference"])
    X = P.resolve_model("remimazolam:eleveld", *REF, opioids=True)
    check("opioids ignored by other models", near(X["params"]["cl1"], 1.12) and X["opioids"] is False)

    # stanpumpR's variant keeps its own numbers (sized by fat-free mass): same at the reference, different elsewhere
    S = P.resolve_model("remimazolam:eleveld", *REF)["params"]
    check("FFM variant unchanged at reference", near(S["v1"], 4.31) and near(S["cl1"], 1.12) and near(S["v3"], 18.6))
    s2 = P.resolve_model("remimazolam:eleveld", 50, 155, 80, "female")["params"]
    p2 = P.resolve_model("remimazolam:eleveld-paper", 50, 155, 80, "female")["params"]
    check("paper CL above the FFM variant for a small elderly woman", 1.05 < p2["cl1"] / s2["cl1"] < 1.25,
          f"{p2['cl1']:.4f} vs {s2['cl1']:.4f}")

    keys = [k for k, v in P.MODELS.items() if v[0] == "remimazolam" and k not in P.SIM_ONLY_MODELS]
    check("paper model is the first remimazolam model offered", keys[0] == "remimazolam:eleveld-paper", str(keys))
    check("stanpumpR backend default untouched", P.API_DEFAULT_MODEL["remimazolam"] == "remimazolam:eleveld")


# --------------------------------------------------------------- 2. Zhou 2020 (simulator only)
def test_zhou():
    K = P.resolve_model("remimazolam:zhou", 70, 175, 35, "male")        # BMI 22.9
    pr = K["params"]
    # Table 2, per 70 kg, written out independently: L and L/h
    cl, v1, q_a, v_a, q_b, v_b = 61.6, 2.92, 22.9, 19.1, 69.6, 9.81
    check("zhou V1", near(pr["v1"], v1))
    check("zhou CL", near(pr["cl1"], cl / 60))
    check("zhou fast compartment", near(pr["v2"], v_b) and near(pr["cl2"], q_b / 60))
    check("zhou slow compartment", near(pr["v3"], v_a) and near(pr["cl3"], q_a / 60))
    check("zhou ke0 8.08 /h", near(K["ke0"], 8.08 / 60, 1e-9), str(K["ke0"]))
    F = P.resolve_model("remimazolam:zhou", 70, 175, 35, "female")["params"]
    check("zhou female CL +11 %", near(F["cl1"] / pr["cl1"], 1.11, 1e-12))
    B = P.resolve_model("remimazolam:zhou", 90, 175, 35, "male")        # BMI 29.4
    check("zhou BMI > 25: ke0 x 1.17", near(B["ke0"], 8.08 / 60 * 1.17, 1e-9))
    check("zhou allometry 0.75 / 1", near(B["params"]["cl1"] / pr["cl1"], (90 / 70) ** 0.75, 1e-12)
          and near(B["params"]["v3"] / pr["v3"], 90 / 70, 1e-12))
    check("zhou is simulator-only", "remimazolam:zhou" in P.SIM_ONLY_MODELS)


# --------------------------------------------------------------- 3. PD
def rk4(deriv, y, h):
    k1 = deriv(y)
    k2 = deriv([a + h / 2 * b for a, b in zip(y, k1)])
    k3 = deriv([a + h / 2 * b for a, b in zip(y, k2)])
    k4 = deriv([a + h * b for a, b in zip(y, k3)])
    return [a + h / 6 * (b + 2 * c + 2 * d + e) for a, b, c, d, e in zip(y, k1, k2, k3, k4)]


def test_pd_propofol():
    for age, wt in ((35, 70), (70, 55), (20, 110)):
        pt = dict(age=age, weight=wt, height=170, sex="male")
        K = P.resolve_model("propofol:eleveld", wt, 170, age, "male")
        pd = PD.build("propofol:eleveld2018-bis", K, pt)
        ce50 = 3.08 * math.exp(-0.00635 * (age - 35))
        check(f"propofol Ce50 age {age}", near(pd["ce50"], ce50, 1e-12))
        check(f"propofol BIS ke0 wt {wt}", near(pd["ke0"], 0.146 * (wt / 70) ** -0.25, 1e-9), str(pd["ke0"]))
        check(f"propofol delay age {age}", near(pd["lagS"], 15 + math.exp(0.0517 * age), 1e-12))
        check("propofol baseline 93.0", pd["bis"](0.0) == 93.0)
        check("BIS at Ce50 is half of baseline", near(pd["bis"](ce50), 46.5, 1e-12))
        lo, hi = 0.5 * ce50, 2 * ce50
        check("gamma 1.89 below Ce50", near(pd["bis"](lo), 93.0 / (1 + 0.5 ** 1.89), 1e-12))
        check("gamma 1.47 above Ce50", near(pd["bis"](hi), 93.0 / (1 + 2 ** 1.47), 1e-12))
        check("BIS falls as Ce rises", all(pd["bis"](a) > pd["bis"](a + 0.05) for a in [i * 0.05 for i in range(200)]))
    # the other reading of the paper (equation on p. 948) differs by no more than about 5 BIS
    pd = PD.build("propofol:eleveld2018-bis", P.resolve_model("propofol:eleveld", *REF), dict(age=35, weight=70, height=170, sex="male"))
    alt = lambda c: 93.0 / (1 + (c / 3.08) ** (1.47 if c < 3.08 else 1.89))     # noqa: E731
    worst = max(abs(pd["bis"](c) - alt(c)) for c in [i * 0.01 for i in range(1, 2000)])
    check("gamma reading matters by at most 5.3 BIS", 4.5 < worst < 5.3, f"{worst:.2f}")
    # pairing rules
    for bad in ("propofol:schnider", "propofol:marsh", "remimazolam:eleveld-paper"):
        try:
            PD.build("propofol:eleveld2018-bis", P.resolve_model(bad, *REF), dict(age=35, weight=70, height=170, sex="male"))
            check(f"PD refused for {bad}", False, "accepted")
        except ValueError:
            check(f"PD refused for {bad}", True)
    check("pairs", PD.pairs("propofol:eleveld") == ["propofol:eleveld2018-bis"] and PD.pairs("propofol:schnider") == []
          and PD.pairs("remimazolam:eleveld-paper") == ["remimazolam:eleveld2025-bis"] and PD.pairs("remimazolam:zhou") == [])


def test_pd_remimazolam():
    for age, wt, op in ((35, 70, False), (75, 50, True), (25, 100, False)):
        pt = dict(age=age, weight=wt, height=170, sex="male")
        K = P.resolve_model("remimazolam:eleveld-paper", wt, 170, age, "male", opioids=op)
        pd = PD.build("remimazolam:eleveld2025-bis", K, pt, opioids=op)
        check(f"rema BIS ke0 age {age}", near(pd["ke0"], 0.145 * math.exp(-0.0106 * (age - 35)), 1e-9), str(pd["ke0"]))
        check(f"rema Ce50 age {age}", near(pd["ce50"], 0.982 * math.exp(-0.0164 * (age - 35)), 1e-12))
        check("rema baseline and delay", pd["bis"](0, 0) == 93.7 and pd["lagS"] == 15.0)
        ce50 = pd["ce50"]
        check("rema BIS at Ce50, no metabolite", near(pd["bis"](ce50, 0), 93.7 / 2, 1e-12))
        check("metabolite at Ca50 competes", near(pd["bis"](ce50, 8.41), 93.7 * (1 - 1 / 3), 1e-12))
        mp = pd["met"]["params"]
        size = (wt / 70) ** 0.518
        check("CNS7054 parameters", near(mp["v1"], 6.85 * size) and near(mp["v2"], 5.12 * size)
              and near(mp["cl"], 0.0665 * size ** 0.75 * (math.exp(-0.328) if op else 1))
              and near(mp["q2"], 0.141 * size ** 0.75 * math.exp(0.0157 * (age - 35)))
              and near(mp["kdepot"], 0.215 * size ** -0.25) and near(mp["ratio"], 425.3 / 439.3))
        coef, rate = pd["met"]["coef"], pd["met"]["rate"]
        check("metabolite starts at zero", abs(sum(coef)) < 1e-12, str(sum(coef)))
        check("metabolite starts flat", abs(sum(c * r for c, r in zip(coef, rate))) < 1e-12)
        check("metabolite AUC = ratio / CLm", near(sum(c / r for c, r in zip(coef, rate)), mp["ratio"] / mp["cl"], 1e-9))

        # bolus 0.2 mg/kg at 0, infusion 1 mg/kg/h for 90 min, then off; compare with RK4 at several times
        pr = K["params"]
        km10, km12, km21 = mp["cl"] / mp["v1"], mp["q2"] / mp["v1"], mp["q2"] / mp["v2"]
        rate_in = wt / 60.0
        state = {"u": rate_in}

        def deriv(y):
            a1, a2, a3, d, m1, m2, ce = y
            return [state["u"] - (pr["k10"] + pr["k12"] + pr["k13"]) * a1 + pr["k21"] * a2 + pr["k31"] * a3,
                    pr["k12"] * a1 - pr["k21"] * a2, pr["k13"] * a1 - pr["k31"] * a3,
                    mp["ratio"] * pr["k10"] * a1 - mp["kdepot"] * d,
                    mp["kdepot"] * d - (km10 + km12) * m1 + km21 * m2, km12 * m1 - km21 * m2,
                    pd["ke0"] * (a1 / pr["v1"] - ce)]

        y = [0.2 * wt, 0, 0, 0, 0, 0, 0]
        h, t = 0.005, 0.0
        steps = int(round(150 / h))
        marks = {int(round(m / h)): m for m in (5, 30, 90, 150)}
        for n in range(1, steps + 1):
            state["u"] = rate_in if (n - 1) * h < 90 - 1e-9 else 0.0
            y = rk4(deriv, y, h)
            if n in marks:
                m = marks[n]
                H = {"pieces": [(-m, min(0.0, 90 - m), rate_in)], "boluses": [(-m, 0.2 * wt)]}
                cp = PD.history_conc(H, K["pbolus"], K["lambda3"])
                ca = PD.history_conc(H, coef, rate)
                ce = PD.history_conc(H, pd["site"]["coef"], pd["site"]["rate"])
                check(f"Cp closed form vs RK4 at {m} min (age {age})", near(cp, y[0] / pr["v1"], 2e-5), f"{cp} vs {y[0] / pr['v1']}")
                check(f"CNS7054 closed form vs RK4 at {m} min", near(ca, y[4] / mp["v1"], 2e-5), f"{ca} vs {y[4] / mp['v1']}")
                check(f"BIS effect site vs RK4 at {m} min", near(ce, y[6], 2e-5), f"{ce} vs {y[6]}")
                r = PD.predict(pd, H)
                lag = pd["lagS"] / 60
                want = pd["bis"](PD.history_conc(H, pd["site"]["coef"], pd["site"]["rate"], -lag),
                                 PD.history_conc(H, coef, rate, -lag))
                check(f"predict uses the delayed concentrations at {m} min", near(r["bis"], want, 1e-12) and near(r["ce"], ce) and near(r["ca"], ca))
    # history_conc agrees with the engine's own closed form for Cp and Ce
    K = P.resolve_model("remifentanil:minto", *REF)
    H = {"pieces": [(-40.0, -25.0, 7.0), (-25.0, -3.0, 4.2), (-3.0, 0.0, 0.0)], "boluses": [(-40.0, 50.0), (-10.0, 20.0)]}
    S = E.states_from_history(H, K)
    check("history_conc = engine Cp", near(PD.history_conc(H, K["pbolus"], K["lambda3"]), sum(S["p"]), 1e-10))
    check("history_conc = engine Ce", near(PD.history_conc(H, K["ebolus"], K["lambda4"]), sum(S["e"]), 1e-10))
    S5 = E.states_from_history({"pieces": [(-35.0, -20.0, 7.0), (-20.0, 0.0, 4.2)], "boluses": [(-35.0, 50.0), (-5.0, 20.0)]}, K)
    check("history_conc looking 5 min back", near(PD.history_conc(H, K["ebolus"], K["lambda4"], -5.0), sum(S5["e"]), 1e-10))


# --------------------------------------------------------------- 4. simulator and solver
PT = {"age": 45, "weight": 68, "height": 165, "sex": "female"}


def test_simulate():
    req = {"patient": PT, "model": "propofol:eleveld", "compare": "propofol:schnider", "conc": 10, "minutes": 60,
           "bolus": {"amount": 1.5, "units": "mg/kg", "rateMlH": 438}, "steps": [{"t": 0, "rate": 6, "units": "mg/kg/hr"},
                                                                                  {"t": 20, "rate": 30, "units": "mL/hr"}]}
    r = SIM.simulate(req)
    check("simulate ok", r["ok"] and len(r["curves"]) == 2 and r["units"] == "mcg/mL")
    bolus_mg, brate = 1.5 * 68, 438 * 10 / 60
    d = bolus_mg / brate
    pieces = r["dosing"]["pieces"]
    check("bolus runs at the pump's rate", near(pieces[0][1], d, 1e-4) and near(pieces[0][2], brate, 1e-4), str(pieces[0]))
    check("maintenance starts when the bolus ends", near(pieces[1][0], d, 1e-4) and near(pieces[1][2], 6 * 68 / 60, 1e-4), str(pieces[1]))
    check("step in mL/hr converted", near(pieces[2][0], 20) and near(pieces[2][3], 30, 1e-4))
    total = bolus_mg + 6 * 68 / 60 * (20 - d) + 30 * 10 / 60 * 40
    check("total dose", near(r["dosing"]["totalMass"], total, 1e-4), f"{r['dosing']['totalMass']} vs {total}")
    # curves against the engine's own propagation
    K = P.resolve_model("propofol:eleveld", 68, 165, 45, "female")
    S = {"p": [0.0] * 3, "e": [0.0] * 4}
    S = E.advance(S, d, brate, K)
    S = E.advance(S, 20 - d, 6 * 68 / 60, K)
    i20 = r["t"].index(20.0)
    check("Cp at 20 min = engine", near(r["curves"][0]["cp"][i20], sum(S["p"]), 1e-4), f"{r['curves'][0]['cp'][i20]} vs {sum(S['p'])}")
    check("Ce at 20 min = engine", near(r["curves"][0]["ce"][i20], sum(S["e"]), 1e-4))
    S = E.advance(S, 40, 30 * 10 / 60, K)
    check("Ce at 60 min = engine", near(r["curves"][0]["ce"][-1], sum(S["e"]), 1e-4))
    check("PD only with its own PK model", r["curves"][0]["pd"]["key"] == "propofol:eleveld2018-bis" and r["curves"][1]["pd"] is None)
    bis = r["curves"][0]["pd"]["bis"]
    check("BIS starts at baseline and stays there for the delay", bis[0] == 93.0 and bis[1] == 93.0)
    check("BIS within 0-93", all(0 <= b <= 93.0 for b in bis))
    check("key values", near(r["curves"][0]["keyValues"]["endCe"], r["curves"][0]["ce"][-1]) and r["curves"][0]["keyValues"]["css"] is not None)
    # a hand bolus is instantaneous: Cp(0) = dose / V1
    r2 = SIM.simulate({"patient": PT, "model": "remimazolam:eleveld-paper", "compare": "remimazolam:zhou", "conc": 2.5,
                       "minutes": 30, "opioids": True, "bolus": {"amount": 12, "units": "mg", "rateMlH": None}})
    K2 = P.resolve_model("remimazolam:eleveld-paper", 68, 165, 45, "female", opioids=True)
    check("hand bolus: Cp(0) = dose / V1", near(r2["curves"][0]["cp"][0], 12 / K2["params"]["v1"], 1e-4))
    check("opioid flag reaches the model", r2["curves"][0]["opioids"] is True and r2["curves"][1]["opioids"] is False)
    check("metabolite curve present and rising", r2["curves"][0]["pd"]["ca"][0] == 0 and r2["curves"][0]["pd"]["ca"][-1] > 0)
    check("zhou curve drawn without PD", r2["curves"][1]["key"] == "remimazolam:zhou" and r2["curves"][1]["pd"] is None)
    # TCI mode: the engine's own rate rule holds the target
    r3 = SIM.simulate({"patient": PT, "model": "remifentanil:minto", "conc": 50, "minutes": 40, "mode": "tci",
                       "tci": {"site": "effect", "targets": [{"t": 0, "value": 3}, {"t": 20, "value": 5}]}})
    ce = r3["curves"][0]["ce"]
    i15, i35 = min(range(len(r3["t"])), key=lambda i: abs(r3["t"][i] - 15)), min(range(len(r3["t"])), key=lambda i: abs(r3["t"][i] - 35))
    check("TCI holds 3 then 5", abs(ce[i15] - 3) < 0.03 and abs(ce[i35] - 5) < 0.05, f"{ce[i15]} {ce[i35]}")
    check("TCI never overshoots by more than 2 %", max(ce[:r3["t"].index(20.0)]) < 3.06 and max(ce) < 5.1, f"{max(ce)}")


def expect_error(name, fn, *args, **kw):
    try:
        fn(*args, **kw)
        check(name, False, "accepted")
    except SIM.SimError as e:
        check(name, True, str(e))


def test_validation():
    base = {"patient": PT, "model": "propofol:eleveld", "conc": 10, "minutes": 60}
    expect_error("rate above the pump ceiling refused", SIM.simulate, dict(base, steps=[{"t": 0, "rate": 500, "units": "mL/hr"}]))
    expect_error("bolus rate above the ceiling refused", SIM.simulate, dict(base, bolus={"amount": 50, "units": "mg", "rateMlH": 600}))
    expect_error("more than 12 h refused", SIM.simulate, dict(base, minutes=721))
    expect_error("unknown model refused", SIM.simulate, dict(base, model="propofol:nope"))
    expect_error("unknown units refused", SIM.simulate, dict(base, steps=[{"t": 0, "rate": 5, "units": "furlong/hr"}]))
    expect_error("compare model of another drug refused", SIM.simulate, dict(base, compare="remifentanil:minto"))
    expect_error("PD of another model refused", SIM.simulate, dict(base, pd="remimazolam:eleveld2025-bis"))
    expect_error("bad patient refused", SIM.simulate, dict(base, patient=dict(PT, weight=0)))
    expect_error("negative rate refused", SIM.simulate, dict(base, steps=[{"t": 0, "rate": -1, "units": "mL/hr"}]))
    expect_error("NaN refused", SIM.simulate, dict(base, steps=[{"t": 0, "rate": float("nan"), "units": "mL/hr"}]))
    expect_error("solver: unknown kind", SIM.solve, dict(base, target=3, kind="magic"))
    expect_error("solver: target far above the library range", SIM.solve, dict(base, target=1000, kind="rate"))
    r = SIM.simulate(dict(base, max_rate=1), max_rate_ml_h=100)
    check("ceiling comes from the caller, not the request", r["ok"])
    expect_error("ceiling 100 applies", SIM.simulate, dict(base, steps=[{"t": 0, "rate": 120, "units": "mL/hr"}]), max_rate_ml_h=100)


def test_solver():
    for model, conc, target, basis in (("propofol:eleveld", 10, 3.0, "ce"), ("remimazolam:eleveld-paper", 2.5, 0.6, "ce"),
                                       ("remifentanil:minto", 50, 4.0, "cp"), ("propofol:schnider", 10, 3.5, "ce")):
        base = {"patient": PT, "model": model, "conc": conc, "basis": basis, "target": target, "bolusRateMlH": 438}
        pick = "ce" if basis == "ce" else "cp"

        def run(apply, minutes):
            q = {"patient": PT, "model": model, "conc": conc, "minutes": minutes, "bolus": apply["bolus"], "steps": apply["steps"]}
            return SIM.simulate(q)

        def at(r, t):
            i = min(range(len(r["t"])), key=lambda k: abs(r["t"][k] - t))
            return r["curves"][0][pick][i]

        # rate for a time, with a fixed bolus
        K = P.resolve_model(model, PT["weight"], PT["height"], PT["age"], PT["sex"])
        mass = K["massUnits"]
        s = SIM.solve(dict(base, kind="rate", rate={"at": 30, "bolus": {"amount": 0.3 * conc, "units": mass}}))
        r = run(s["apply"], 30)
        check(f"{model}: solved rate reaches target at 30 min", near(at(r, 30), target, 2e-4), f"{at(r, 30)} vs {target}")
        s = SIM.solve(dict(base, kind="rate", rate={"at": "css"}))
        check(f"{model}: Css rate = target x CL", near(s["rate"]["base"], target * K["params"]["cl1"], 1e-5))
        # loading dose
        s = SIM.solve(dict(base, kind="loading", loading={"tHold": 60}))
        r = run(s["apply"], 60)
        c = r["curves"][0][pick]
        check(f"{model}: loading plan holds target at 60 min", near(c[-1], target, 2e-4), f"{c[-1]}")
        check(f"{model}: loading plan overshoots by no more than 0.2 % (+ grid)", max(c) <= target * 1.004, f"{max(c)}")
        check(f"{model}: loading plan status", s["status"] in ("ok", "no-bolus", "bolus-ceiling"), s["status"])
        if s["status"] == "ok":
            more = dict(s["apply"], bolus=dict(s["apply"]["bolus"], amount=s["apply"]["bolus"]["amount"] * 1.1))
            check(f"{model}: a 10 % larger bolus would overshoot", max(run(more, 60)["curves"][0][pick]) > target * 1.002)
        # schedule
        s = SIM.solve(dict(base, kind="schedule", schedule={"preset": "std", "bolus": s["apply"]["bolus"]}))
        r = run(s["apply"], 360)
        ends = [15, 30, 60, 120, 180, 240, 300, 360]
        worst = max(abs(at(r, t) - target) / target for t in ends)
        check(f"{model}: schedule is back on target at every block end", worst < 1e-3, f"worst {worst:.2e}")
        check(f"{model}: schedule reports its band", s["min"] <= target * 1.001 and s["max"] >= target * 0.999 and len(s["steps"]) == 8)


# --------------------------------------------------------------- 5. isolation from the pump
def test_isolation():
    src = open(os.path.join(HERE, "tci_pkpd.py"), encoding="utf-8").read()
    mods = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add((node.module or "").split(".")[0])
    check("tci_pkpd imports only math and the model modules", mods == {"__future__", "math", "tci_engine", "tci_pd", "tci_pk"}, str(sorted(mods)))
    src = open(os.path.join(HERE, "tci_pd.py"), encoding="utf-8").read()
    mods = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add((node.module or "").split(".")[0])
    check("tci_pd imports only math and tci_pk", mods == {"__future__", "math", "tci_pk"}, str(sorted(mods)))


def test_pages():
    for name in ("status.html", "pkpd.html"):
        s = open(os.path.join(HERE, name), encoding="utf-8").read()
        s = re.sub(r"<!--.*?-->", "", s, flags=re.S)             # the header comment names a GitHub repository
        s = re.sub(r"xmlns='http://www\.w3\.org/2000/svg'", "", s)   # a namespace name inside a data: icon, not an address
        urls = re.findall(r"""(?:https?:)?//[A-Za-z0-9.-]+\.[A-Za-z]{2,}""", s)
        check(f"{name}: no outside address", not urls, str(urls[:3]))
        check(f"{name}: no @import or remote url()", not re.search(r"@import|url\(\s*['\"]?(?:https?:)?//", s))
        check(f"{name}: banner", "BENCH / WATER ONLY" in s)
    s = open(os.path.join(HERE, "pkpd.html"), encoding="utf-8").read()
    check("pkpd.html calls only its three endpoints", set(re.findall(r"""["'](/api/[a-z]+)["']""", s)) == {"/api/simulate", "/api/plan", "/api/meta"},
          str(set(re.findall(r"""["'](/api/[a-z]+)["']""", s))))
    check("pkpd.html does no kinetics itself", not re.search(r"Math\.exp|lambda|k10|ke0\s*\*", re.sub(r"//.*", "", s.split("<script>")[1])))


def free_port():
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        return so.getsockname()[1]


def test_http():
    port = free_port()
    with tempfile.TemporaryDirectory() as tmp:
        out = open(os.path.join(tmp, "out.txt"), "w")
        proc = subprocess.Popen([sys.executable, os.path.join(HERE, "tci_as50.py"), "--sim", "--speed", "20", "--yes", "--no-stdin",
                                 "--model", "remimazolam:eleveld-paper", "--opioids", "--pd", "auto", "--conc", "2.5",
                                 "--target", "0.5", "--http-port", str(port)], stdout=out, stderr=subprocess.STDOUT, cwd=HERE)
        base = f"http://127.0.0.1:{port}"

        def get(path):
            with urllib.request.urlopen(base + path, timeout=10) as r:
                return r.status, r.read()

        def post(path, body, token):
            req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "X-TCI-Token": token})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read() or b"{}")

        try:
            page = None
            for _ in range(80):
                try:
                    page = get("/pkpd")[1].decode()
                    break
                except OSError:
                    time.sleep(0.25)
            check("GET /pkpd answers", page is not None and "PK/PD 시뮬레이터" in page)
            if page is None:
                return
            token = re.search(r'const TOKEN = "([^"]+)"', page).group(1)
            check("page carries a session token", token and token != "__TOKEN__")
            meta = json.loads(get("/api/meta")[1])
            keys = [m["key"] for m in meta["models"]]
            check("meta lists the new models", "remimazolam:eleveld-paper" in keys and "remimazolam:zhou" in keys)
            check("meta marks zhou simulator-only", next(m for m in meta["models"] if m["key"] == "remimazolam:zhou")["simOnly"] is True)
            check("meta offers the PD models", {p["key"] for p in meta["pdModels"]} == set(PD.PD_MODELS))
            for _ in range(80):                                  # wait until the pump runs and BIS is predicted
                st = json.loads(get("/api/state")[1])["pumps"][0]
                if st.get("bisPred") is not None and st.get("elapsed", 0) > 60 and st["pump"]["running"]:
                    break
                time.sleep(0.25)
            check("snapshot carries the PD model", st["pd"]["key"] == "remimazolam:eleveld2025-bis" and st["cfg"]["opioids"] is True)
            check("predicted BIS in range", st["bisPred"] is not None and 20 < st["bisPred"] < 93.7, str(st.get("bisPred")))
            check("series rows carry predicted BIS", len(st["series"][-1]) == 8 and st["series"][-1][7] is not None)
            check("model summary shows the opioid term", st["model"]["opioids"] is True and "opioids present" in st["model"]["reference"])

            sim = {"patient": PT, "model": "propofol:eleveld", "conc": 10, "minutes": 30,
                   "bolus": {"amount": 1, "units": "mg/kg", "rateMlH": 438}, "steps": [{"t": 0, "rate": 6, "units": "mg/kg/hr"}]}
            code, _ = post("/api/simulate", sim, "wrong-token")
            check("simulate needs the token", code == 403, str(code))
            before = json.loads(get("/api/state")[1])["pumps"][0]
            code, r = post("/api/simulate", sim, token)
            check("POST /api/simulate", code == 200 and r["ok"] and len(r["curves"][0]["cp"]) == len(r["t"]), str(code))
            code, r = post("/api/simulate", dict(sim, steps=[{"t": 0, "rate": 999, "units": "mL/hr"}]), token)
            check("simulate refuses a rate above --max-rate", code == 400 and "438" in r.get("msg", ""), str(r))
            code, r = post("/api/plan", {"patient": PT, "model": "propofol:eleveld", "conc": 10, "basis": "ce", "target": 3,
                                         "kind": "loading", "loading": {"tHold": 30}, "bolusRateMlH": 438}, token)
            check("POST /api/plan", code == 200 and r["ok"] and r["kind"] == "loading" and r["rate"]["mlH"] > 0, str(code))
            code, r = post("/api/simulate", {"patient": PT, "model": "remifentanil:minto", "conc": 50, "minutes": 20, "mode": "tci",
                                             "tci": {"site": "effect", "targets": [{"t": 0, "value": 3}]}}, token)
            check("simulate TCI mode follows the AS50 rate grid", code == 200 and all(
                abs(p[3] - round(p[3], 2 if p[3] < 10 else (1 if p[3] < 100 else 0))) < 1e-6 for p in r["dosing"]["pieces"]), str(code))
            after = json.loads(get("/api/state")[1])["pumps"][0]
            same = ("cfg", "model", "pd", "target", "site", "drug", "state", "fault", "paused", "presetTarget", "cpMax", "ceAwake")
            check("simulator calls leave the pump's configuration and target alone", all(before[k] == after[k] for k in same),
                  str([k for k in same if before[k] != after[k]]))
            # the pump itself may be between infusions here (effect-site TCI stops it while Ce catches up) and
            # the dose can step back a little when the model is matched to the pump's TVI, so this looks at
            # the controller: still in its run state, not paused, no fault, its clock moving on
            check("TCI kept running through the simulator calls", after["state"] == "run" and not after["fault"]
                  and not after["paused"] and after["elapsed"] > before["elapsed"],
                  f"{after['state']} {after['fault']} {after['paused']} {before['elapsed']:.0f}->{after['elapsed']:.0f} s")
            log = "".join(m["msg"] for m in after["log"])
            check("no simulator trace in the pump's log", "simulate" not in log and "propofol" not in log.lower())

            cfg = dict(after["cfg"], model="remimazolam:zhou")
            code, r = post("/api/preview", {"pump": 1, "cfg": cfg}, token)
            check("zhou refused as a pump model", code == 400 and "시뮬레이터" in r.get("msg", ""), str(r))
            cfg = dict(after["cfg"], model="remimazolam:schuttler", pd="remimazolam:eleveld2025-bis")
            code, r = post("/api/preview", {"pump": 1, "cfg": cfg}, token)
            check("PD model refused with a PK model it does not belong to", code == 400, str(r))
            cfg = dict(after["cfg"], pd=None, opioids=False)
            code, r = post("/api/preview", {"pump": 1, "cfg": cfg}, token)
            check("preview without PD", code == 200 and r["pd"] is None and r["model"]["opioids"] is False, str(r)[:120])
            csv_head = get("/api/csv?pump=1")[1].decode().splitlines()
            check("CSV has bis_pred", csv_head[0].split(",")[-1] == "bis_pred" and csv_head[-1].split(",")[-1] != "", csv_head[0])
            code, r = post("/api/event", {"pump": 1, "type": "BIS", "bis": 55}, token)
            ev = json.loads(get("/api/state")[1])["pumps"][0]["events"][-1]
            check("F9 record stores predicted BIS next to the typed one", code == 200 and ev.get("bis") == 55 and ev.get("bis_pred") is not None, str(ev))
            evcsv = get("/api/events.csv?pump=1")[1].decode("utf-8-sig").splitlines()
            check("record sheet has bis_pred", evcsv[0].split(",")[-1] == "bis_pred" and evcsv[-1].split(",")[-1] != "", evcsv[0])
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
            out.close()                                           # the run's own logs stay in logs/ (ignored by git)


def main():
    tests = [test_paper_model, test_zhou, test_pd_propofol, test_pd_remimazolam, test_simulate, test_validation,
             test_solver, test_isolation, test_pages]
    if "--no-http" not in sys.argv:
        tests.append(test_http)
    for t in tests:
        n0, f0 = N[0], len(FAILS)
        try:
            t()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            FAILS.append(f"{t.__name__}: raised {e!r}")
        print(f"{'ok  ' if len(FAILS) == f0 else 'FAIL'} {t.__name__[5:]:16s} {N[0] - n0} checks")
    print("ALL OK" if not FAILS else f"FAILURES ({len(FAILS)})")
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
