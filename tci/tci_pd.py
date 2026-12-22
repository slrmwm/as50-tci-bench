"""Predicted BIS for the AS50 TCI bench controller and its simulator.

BENCH / WATER ONLY. Not validated for clinical use. The numbers this module gives are a
population model's typical prediction drawn next to the pump's Cp/Ce; nothing here feeds the
rate the pump is given.

A pharmacodynamic (PD) model belongs to the pharmacokinetic (PK) model it was estimated
with, so each one is offered only for its own PK key (PD_MODELS[...]["pk"]):

  propofol:eleveld2018-bis      with propofol:eleveld
      Eleveld DJ, Colin P, Absalom AR, Struys MMRF. Br J Anaesth 2018;120(5):942-959,
      doi 10.1016/j.bja.2018.01.018, PMID 29661412. PD: Table 3 and the equations on p. 948.
        Ce50     = 3.08 exp(-0.00635 (AGE - 35))  ug/mL     (Theta1, Theta7)
        ke0      = 0.146 (WGT/70)^-0.25  /min, arterial     (Theta2)
        baseline = 93.0                                      (Theta3)
        gamma    = 1.89 for Ce < Ce50, 1.47 for Ce > Ce50    (Theta9, Theta4: Table 3's labels)
        delay    = 15 + exp(0.0517 AGE)  seconds             (Theta6)
        BIS      = baseline Ce50^gamma / (Ce50^gamma + Ce^gamma)
      The paper is not consistent about gamma: Table 3 labels Theta4 (1.47) "Ce > Ce50" and
      Theta9 (1.89) "Ce < Ce50", the summarised equation on p. 948 assigns them the other
      way round. Table 3's labels are followed here (as most open implementations do); only
      the supplementary NONMEM control stream can settle it. At Ce50 both give BIS 46.5;
      away from it the two readings differ by up to 5.2 BIS on either side (for a 35-year-old
      at Ce 1.5 ug/mL: 74.0 against 69.0; at 5 ug/mL: 30.6 against 26.6; test_pkpd.py checks this).

  remimazolam:eleveld2025-bis   with remimazolam:eleveld-paper (and remimazolam:eleveld, the
                                stanpumpR fat-free-mass variant of the same paper's PK)
      Eleveld DJ, Colin PJ, Van den Berg JP, Koomen JV, Stoehr T, Struys MMRF. Br J Anaesth
      2025;135(1):206-217, doi 10.1016/j.bja.2025.02.038, PMID 40312166 (PMC12597572).
      PD: Table 1 and the BIS equation in Methods.
        ke0      = 0.145 exp(-10.6/1000 (AGE - 35))  /min    (the BIS effect site; the TCI
                                                              effect site, 0.298/min, is MOAA/S)
        Ce50     = 0.982 exp(-16.4/1000 (AGE - 35))  ug/mL
        baseline = 93.7      Ca50 = 8.41 ug/mL (CNS7054, the metabolite, arterial)
        BIS      = baseline (1 - (Ce/Ce50) / (1 + Ce/Ce50 + Ca/Ca50)),  delay 15 s
      gamma is 1: the paper's BIS equation has no exponent (it was not estimated), and
      neither has the supplement's $ERR block (stanpumpR papers/digests/PMID_40312166.md).
      CNS7054 (Table 1): all remimazolam eliminated goes through a depot (Kdepot 0.215 /min)
      into a two-compartment model, V1 6.85 L, V2 5.12 L, CL 0.0665 L/min, Q2 0.141 L/min;
      size (WGT/70)^0.518, opioids on CL exp(-32.8/100), age on Q2 exp(15.7/1000 (AGE-35)).
      From the supplement's control stream, through the same digest and not read by us in
      the original: the mass ratio 425.3/439.3 on the flux into the depot, size^0.75 on CL
      and size^-0.25 on Kdepot. Size^0.75 on Q2 is our assumption (the parent's rule).
      The renal (ESRD) and hepatic terms are not offered.

The BIS effect site has its own ke0, different from the one TCI steers by. It is carried as
a second set of kinetics, tci_pk.build_kinetics(same six PK parameters, the PD ke0), and
evaluated in closed form over the infusion history like Cp and Ce; the metabolite is a sum
of six exponentials built by partial fractions. No numerical integration.

Units as in tci_pk: minutes, litres, mg (so ug/mL) for both drugs here.
"""
from __future__ import annotations

import math

import tci_pk as P

MW_REMIMAZOLAM = 439.3
MW_CNS7054 = 425.3
PK_SIX = ("v1", "v2", "v3", "cl1", "cl2", "cl3")


# --------------------------------------------------------------- closed form
def history_conc(H, coef, lam, t=0.0):
    """Value at time t of a linear system whose response to a unit bolus is
    sum(coef[i] * exp(-lam[i] * tau)), driven by the infusion history H.

    H is tci_engine.build_history's result: pieces (start, end, rate) and boluses (time,
    amount), in minutes relative to "now" (so <= 0) and base mass. t is on the same axis;
    t = 0 is now, t < 0 looks back (used for the BIS delay)."""
    c = 0.0
    for start, end, rate in H["pieces"]:
        if rate == 0 or start >= t:
            continue
        e = min(end, t)
        if e <= start:
            continue
        for a, l in zip(coef, lam):
            if l > 0:
                c += a / l * rate * math.exp(-l * (t - e)) * (-math.expm1(-l * (e - start)))
            else:
                c += a * rate * (e - start)
    for tb, amount in H["boluses"]:
        if tb > t:
            continue
        for a, l in zip(coef, lam):
            c += a * amount * math.exp(-l * (t - tb))
    return c


def _distinct(rate, others):
    """Nudge a rate off the others so that the partial fractions stay finite."""
    r = rate
    for _ in range(8):
        if all(abs(r - o) > 1e-9 * max(r, o) for o in others):
            return r
        r *= 1 + 1e-7
    return r


def metabolite_response(K, v1m, v2m, clm, q2m, kdepot, ratio):
    """CNS7054 arterial concentration after a unit bolus of remimazolam, as six exponentials.

    Remimazolam leaves its central compartment at CL x Cp(t); `ratio` of that mass enters a
    depot, which empties first-order (kdepot) into a two-compartment model. With
    Cp(t) = sum pb_i exp(-l_i t) and the metabolite's unit disposition
    g(t) = sum m_j exp(-u_j t), the Laplace transform is

        Ca(s) = ratio CL kdepot  sum_i pb_i/(s + l_i)  1/(s + kdepot)  sum_j m_j/(s + u_j)

    and each term pb_i m_j / ((s+l_i)(s+kdepot)(s+u_j)) splits into three simple poles.
    Returns (coef, rate), six of each, in the order l1, l2, l3, kdepot, u1, u2."""
    pb, lam = K["pbolus"], K["lambda3"]
    if not all(l > 0 for l in lam):
        raise ValueError("the metabolite model needs a three-compartment parent")
    cl = K["params"]["cl1"]
    k10, k12, k21 = clm / v1m, q2m / v1m, q2m / v2m
    b, c = k10 + k12 + k21, k10 * k21
    root = math.sqrt(b * b - 4 * c)
    u1, u2 = (b + root) / 2, (b - root) / 2
    kd = _distinct(kdepot, lam)
    u1 = _distinct(u1, list(lam) + [kd])
    u2 = _distinct(u2, list(lam) + [kd, u1])
    u = [u1, u2]
    m = [(k21 - u1) / (u2 - u1) / v1m, (k21 - u2) / (u1 - u2) / v1m]
    f = ratio * cl * kd
    coef = [f * pb[i] * sum(m[j] / ((kd - lam[i]) * (u[j] - lam[i])) for j in range(2)) for i in range(3)]
    coef.append(f * sum(pb[i] * m[j] / ((lam[i] - kd) * (u[j] - kd)) for i in range(3) for j in range(2)))
    coef += [f * m[j] * sum(pb[i] / ((lam[i] - u[j]) * (kd - u[j])) for i in range(3)) for j in range(2)]
    return coef, list(lam) + [kd] + u


# --------------------------------------------------------------- the models
def _propofol_eleveld2018(K, patient, opioids):
    age, wt = patient["age"], patient["weight"]
    ce50 = 3.08 * math.exp(-0.00635 * (age - 35))
    ke0 = 0.146 * (wt / 70.0) ** -0.25
    base = 93.0
    g_low, g_high = 1.89, 1.47            # Ce < Ce50, Ce > Ce50 (Table 3's labels)

    def bis(ce, ca=0.0):
        if ce <= 0:
            return base
        x = (ce / ce50) ** (g_low if ce < ce50 else g_high)
        return base / (1.0 + x)

    return dict(ke0=ke0, ce50=ce50, baseline=base, lagS=15.0 + math.exp(0.0517 * age), bis=bis,
                gamma=[g_low, g_high], met=None)


def cns7054_parameters(patient, opioids=False):
    """CNS7054 disposition for one patient (Eleveld 2025 Table 1; see the module docstring)."""
    age, wt = patient["age"], patient["weight"]
    size = (wt / 70.0) ** 0.518
    return dict(v1=6.85 * size, v2=5.12 * size,
                cl=0.0665 * size ** 0.75 * (math.exp(-32.8 / 100) if opioids else 1.0),
                q2=0.141 * size ** 0.75 * math.exp(15.7 / 1000 * (age - 35)),
                kdepot=0.215 * size ** -0.25, ratio=MW_CNS7054 / MW_REMIMAZOLAM)


def _remimazolam_eleveld2025(K, patient, opioids):
    age = patient["age"]
    ce50 = 0.982 * math.exp(-16.4 / 1000 * (age - 35))
    ke0 = 0.145 * math.exp(-10.6 / 1000 * (age - 35))
    base, ca50 = 93.7, 8.41
    mp = cns7054_parameters(patient, opioids)
    coef, rate = metabolite_response(K, mp["v1"], mp["v2"], mp["cl"], mp["q2"], mp["kdepot"], mp["ratio"])

    def bis(ce, ca=0.0):
        x = max(0.0, ce) / ce50
        return base * (1.0 - x / (1.0 + x + max(0.0, ca) / ca50))

    return dict(ke0=ke0, ce50=ce50, baseline=base, lagS=15.0, bis=bis, gamma=[1.0, 1.0],
                met=dict(coef=coef, rate=rate, ca50=ca50, params=mp))


PD_MODELS = {
    # key: drug, the PK keys it may be drawn with, label, reference, builder
    "propofol:eleveld2018-bis": dict(
        drug="propofol", pk=("propofol:eleveld",), fn=_propofol_eleveld2018,
        label="BIS Eleveld 2018",
        reference="Eleveld DJ et al., Br J Anaesth 2018;120(5):942-959, PMID 29661412: Table 3, p. 948 "
                  "(gamma 1.89 below Ce50, 1.47 above, as Table 3 labels them)"),
    "remimazolam:eleveld2025-bis": dict(
        drug="remimazolam", pk=("remimazolam:eleveld-paper", "remimazolam:eleveld"), fn=_remimazolam_eleveld2025,
        label="BIS Eleveld 2025 (CNS7054 포함)",
        reference="Eleveld DJ et al., Br J Anaesth 2025;135(1):206-217, PMID 40312166: Table 1 "
                  "(BIS ke0 0.145/min, Ce50 0.982, CNS7054 Ca50 8.41 ug/mL, gamma 1)"),
}


def pairs(pk_key):
    """PD keys that may be shown with this PK model key."""
    return [k for k, v in PD_MODELS.items() if pk_key in v["pk"]]


def build(pd_key, K, patient, opioids=False):
    """The PD model for one patient. K is the PK model's kinetics (tci_pk.resolve_model) and
    must be the model's own, unedited parameters."""
    if pd_key not in PD_MODELS:
        raise KeyError(f"unknown PD model {pd_key!r}")
    spec = PD_MODELS[pd_key]
    if K.get("key") not in spec["pk"]:
        raise ValueError(f"{pd_key} belongs to {', '.join(spec['pk'])}, not to {K.get('key')}")
    if K.get("edited"):
        raise ValueError(f"{pd_key} needs the PK model's own parameters (not user-edited ones)")
    m = spec["fn"](K, patient, opioids)
    site = P.build_kinetics({k: K["params"][k] for k in PK_SIX}, model_ke0=m["ke0"])
    m.update(key=pd_key, label=spec["label"], reference=spec["reference"], pkKey=K["key"],
             site=dict(coef=site["ebolus"], rate=site["lambda4"]), ke0=site["ke0"], tPeak=site["tPeak"])
    return m


def summary(pd):
    """What the status screen and the logs show of a PD model (no callables)."""
    if not pd:
        return None
    out = {k: pd[k] for k in ("key", "label", "reference", "pkKey", "ke0", "tPeak", "ce50", "baseline", "lagS", "gamma")}
    out["ca50"] = pd["met"]["ca50"] if pd["met"] else None
    return out


def predict(pd, H, t=0.0):
    """Predicted BIS at time t of the history H (t = 0: now).

    bis is what the monitor would show at t: the model's value for the concentrations one BIS
    delay earlier. ce and ca are the BIS effect-site and metabolite concentrations at t."""
    lag = pd["lagS"] / 60.0
    s = pd["site"]
    met = pd["met"]
    ca_now = history_conc(H, met["coef"], met["rate"], t) if met else None
    ce_lag = history_conc(H, s["coef"], s["rate"], t - lag)
    ca_lag = history_conc(H, met["coef"], met["rate"], t - lag) if met else 0.0
    return {"bis": pd["bis"](ce_lag, ca_lag), "ce": history_conc(H, s["coef"], s["rate"], t), "ca": ca_now}
