"""Pharmacokinetic models and kinetics for the AS50 TCI bench controller.

BENCH / WATER ONLY. Not validated for clinical use.

Two groups of models, chosen by a key such as "propofol:eleveld":

  Latest models (the stanpumpR TCI API defaults; ported from stanpumpR via
  FauxTCI, MIT licence, Steven L. Shafer):
    propofol:eleveld        Eleveld 2018, Br J Anaesth 120:942 (PMID 29661412), tPeak 1.6 min
    remifentanil:eleveld    Eleveld 2017, Anesthesiology 126:1005 (PMID 28509794),
                            or Kim 2017 (PMID 28509796) when BMI >= 30 and age >= 18
    sufentanil:gepts        Gepts 1995, Anesthesiology 83:1194 (PMID 8533912), tPeak 5.6 min
    remimazolam:eleveld     Eleveld 2025, Br J Anaesth 135:206 (PMID 40312166), ke0 0.2983/min,
                            as stanpumpR runs it: sized by fat-free mass (the paper sizes by
                            total weight), no opioid term

  The paper's own form (not a stanpumpR port):
    remimazolam:eleveld-paper  Eleveld 2025 as printed: the simplified TCI equations of p. 211
                            (= Table 1 / the supplement's NONMEM $THETA), sized by WGT/70,
                            optional opioid term CL x exp(-0.139340), ke0 0.298269/min.
                            The default remimazolam model of the F2 dialog and the simulator.

  Simulator only (pkpd.html comparison curve; not offered for the pump):
    remimazolam:zhou        Zhou 2020, J Clin Anesth 66:109899 (PMID 32585566), Tables 2-3

  Classic models common in Asan Pump and commercial TCI pumps
  (Yi 2019, Acta Anaesthesiol Scand, PMID 30690713: Asan pump with modified
  Marsh, Schnider and Eleveld):
    propofol:schnider       Schnider 1998 (PMID 9605675), ke0 0.456/min fixed
                            (Schnider 1999, PMID 10360845), as commercial pumps run it
    propofol:schnider-tpeak Schnider 1998 with ke0 solved per patient from tPeak 1.6 min,
                            as STANPUMP / stanpumpR run it (see Absalom 2009, PMID 19520702)
    propofol:marsh          modified Marsh: Marsh 1991 (PMID 1859758), V1 0.228 L/kg and the
                            micro-constants of Miller 10e Table 23.6; ke0 1.21/min
                            (Struys 2000, PMID 10691226)
    propofol:marsh-diprifusor  the same Marsh kinetics with the Diprifusor's ke0 0.26/min,
                            as Asan Pump's [Marsh] (Miller 10e Table 23.6; Noh 3rd ed. p.356)
    remifentanil:minto      Minto 1997 (PMID 9009935), ke0 0.595 - 0.007 (age - 40)
    remimazolam:schuttler   Schuttler 2020 (PMID 31972655) as Asan Pump's Remimazolam.ini:
                            V1 4.7 L/75 kg, V2 14.5, V3 15.5 L, CL 1.14/1.04/0.19 L/min, ke0 0.27/min

Units follow stanpumpR: minutes, litres, base mass (mg for mcg/mL drugs, mcg
for ng/mL drugs), so rates are base/min and concentrations base/L (which equal
the target units).
"""
from __future__ import annotations

import math

SEX_MALE = "male"
SEX_FEMALE = "female"

OPTIMIZE_TOL = (2.0 ** -52) ** 0.25
UNIROOT_TOL = math.sqrt(2.0 ** -52)
KE0_SOLVE_MIN = 1e-12
KE0_SOLVE_MAX = 1e6
PEAK_SEARCH_MAX = 4000.0
REMIFENTANIL_KIM_MIN_AGE = 18
DBL_MAX = 1.7976931348623157e308
EPS = 2.0 ** -52

# Library rows (stanpumpR drugDefaults_global.csv via FauxTCI): target band
DRUG_LIBRARY = {
    "propofol": dict(conc="mcg", lower=2.5, upper=4.0, typical=3.0),
    "remifentanil": dict(conc="ng", lower=0.8, upper=2.0, typical=1.2),
    "sufentanil": dict(conc="ng", lower=0.0448, upper=0.112, typical=0.0672),
    "remimazolam": dict(conc="mcg", lower=0.3, upper=0.6, typical=0.45),
}


# --------------------------------------------------------------- numerics
def brent_fmin(f, ax, bx, tol=OPTIMIZE_TOL):
    """R's optimize() (Brent_fmin), minimum abscissa."""
    def fcn(z):
        v = f(z)
        return v if math.isfinite(v) else DBL_MAX
    c = (3 - math.sqrt(5)) * 0.5
    eps = math.sqrt(EPS)
    a, b = ax, bx
    v = a + c * (b - a)
    w = x = v
    d = e = 0.0
    fx = fcn(x)
    fv = fw = fx
    tol3 = tol / 3
    while True:
        xm = (a + b) * 0.5
        tol1 = eps * abs(x) + tol3
        t2 = tol1 * 2
        if abs(x - xm) <= t2 - (b - a) * 0.5:
            break
        p = q = r = 0.0
        if abs(e) > tol1:
            r = (x - w) * (fx - fv)
            q = (x - v) * (fx - fw)
            p = (x - v) * q - (x - w) * r
            q = (q - r) * 2
            if q > 0:
                p = -p
            else:
                q = -q
            r = e
            e = d
        if abs(p) >= abs(q * 0.5 * r) or p <= q * (a - x) or p >= q * (b - x):
            e = (b - x) if x < xm else (a - x)
            d = c * e
        else:
            d = p / q
            u = x + d
            if u - a < t2 or b - u < t2:
                d = tol1 if x < xm else -tol1
        if abs(d) >= tol1:
            u = x + d
        elif d > 0:
            u = x + tol1
        else:
            u = x - tol1
        fu = fcn(u)
        if fu <= fx:
            if u < x:
                b = x
            else:
                a = x
            v, w, x = w, x, u
            fv, fw, fx = fw, fx, fu
        else:
            if u < x:
                a = u
            else:
                b = u
            if fu <= fw or w == x:
                v, fv, w, fw = w, fw, u, fu
            elif fu <= fv or v == x or v == w:
                v, fv = u, fu
    return x


def uniroot(f, lower, upper, tol=OPTIMIZE_TOL, maxit=1000):
    """R's uniroot() (R_zeroin2)."""
    def fcn(x):
        v = f(x)
        if math.isfinite(v):
            return v
        return -DBL_MAX if v == -math.inf else DBL_MAX
    a, b = lower, upper
    fa, fb = f(a), f(b)
    if fa * fb > 0:
        raise ValueError("uniroot: f() values at end points not of opposite sign")
    c, fc = a, fa
    if fa == 0:
        return a
    if fb == 0:
        return b
    it = maxit + 1
    while it > 0:
        it -= 1
        prev_step = b - a
        if abs(fc) < abs(fb):
            a, b, c = b, c, b
            fa, fb, fc = fb, fc, fb
        tol_act = 2 * EPS * abs(b) + tol / 2
        new_step = (c - b) / 2
        if abs(new_step) <= tol_act or fb == 0:
            return b
        if abs(prev_step) >= tol_act and abs(fa) > abs(fb):
            cb = c - b
            if a == c:
                t1 = fb / fa
                p = cb * t1
                q = 1.0 - t1
            else:
                q = fa / fc
                t1 = fb / fc
                t2 = fb / fa
                p = t2 * (cb * q * (q - t1) - (b - a) * (t1 - 1.0))
                q = (q - 1.0) * (t1 - 1.0) * (t2 - 1.0)
            if p > 0:
                q = -q
            else:
                p = -p
            if p < (0.75 * cb * q - abs(tol_act * q) / 2) and p < abs(prev_step * q / 2):
                new_step = p / q
        if abs(new_step) < tol_act:
            new_step = tol_act if new_step > 0 else -tol_act
        a, fa = b, fb
        b += new_step
        fb = fcn(b)
        if (fb > 0 and fc > 0) or (fb < 0 and fc < 0):
            c, fc = a, fa
    return b


# --------------------------------------------------------------- kinetics
def cube(k10, k12, k13, k21, k31):
    """Eigenvalues of the 3-compartment mammillary model, decreasing (R/cube.R)."""
    if k31 > 0:
        a0 = k10 * k21 * k31
        a1 = k10 * k31 + k21 * k31 + k21 * k13 + k10 * k21 + k31 * k12
        a2 = k10 + k12 + k13 + k21 + k31
        p = a1 - (a2 * a2 / 3.0)
        q = (2 * a2 * a2 * a2 / 27.0) - (a1 * a2 / 3.0) + a0
        r1 = math.sqrt(-(p * p * p) / 27.0)
        phi = (-q / 2.0) / r1
        phi = max(-1.0, min(1.0, phi))
        phi = math.acos(phi) / 3.0
        r1 = 2.0 * math.exp(math.log(r1) / 3.0)
        rad = math.pi / 180.0
        roots = [-(math.cos(phi) * r1 - a2 / 3.0),
                 -(math.cos(phi + 120.0 * rad) * r1 - a2 / 3.0),
                 -(math.cos(phi + 240.0 * rad) * r1 - a2 / 3.0)]
    elif k21 > 0:
        a0 = k10 * k21
        a1 = -(k10 + k12 + k21)
        roots = [(-a1 + math.sqrt(a1 * a1 - 4 * a0)) / 2, (-a1 - math.sqrt(a1 * a1 - 4 * a0)) / 2, 0.0]
    else:
        roots = [k10, 0.0, 0.0]
    return sorted(roots, reverse=True)


def separate_eigenvalues(rate, others):
    if not (rate > 0):
        return rate
    value = rate
    for o in others:
        if o > 0 and abs(value - o) < 1e-10 * max(value, o):
            value *= 1 + 1e-8
    return value


def effect_site_peak_time(coef, lam, ke0, upper=PEAK_SEARCH_MAX):
    c = [ci for ci, li in zip(coef, lam) if li > 0]
    l = [li for li in lam if li > 0]
    k = separate_eigenvalues(ke0, l)
    e = [ci * k / (k - li) for ci, li in zip(c, l)]
    window = min(upper, 20 / min(l + [k]))
    s = math.fsum(e)

    def curve(t):
        return math.fsum(ei * math.exp(-li * t) for ei, li in zip(e, l)) - s * math.exp(-k * t)
    return brent_fmin(lambda t: -curve(t), 0.0, window)


def ke0_from_tpeak(tpeak, coef, lam):
    peak_at = lambda z: effect_site_peak_time(coef, lam, z)
    lo, hi = 1e-3, 1.0
    while peak_at(lo) < tpeak and lo > KE0_SOLVE_MIN:
        lo /= 10
    while peak_at(hi) > tpeak and hi < KE0_SOLVE_MAX:
        hi *= 10
    if peak_at(lo) < tpeak:
        return lo
    if peak_at(hi) > tpeak:
        return hi
    return uniroot(lambda z: peak_at(z) - tpeak, lo, hi, UNIROOT_TOL)


def build_kinetics(pk, tpeak=None, ke0=None, model_ke0=None):
    """Six disposition parameters -> eigenvalues, coefficients, ke0, tPeak.

    The layout of tciKinetics() in stanpumpR R/tci.R. `ke0` injects a known
    value as is; `model_ke0` is a model's own ke0 (nudged off the eigenvalues);
    otherwise ke0 is solved from `tpeak`.
    """
    v1, v2, v3 = pk["v1"], pk["v2"], pk["v3"]
    cl1, cl2, cl3 = pk["cl1"], pk["cl2"], pk["cl3"]
    for name in ("v1", "v2", "v3", "cl1", "cl2", "cl3"):
        val = pk[name]
        if not (isinstance(val, (int, float)) and math.isfinite(val)):
            raise ValueError(f"{name} must be a finite number")
    if v1 <= 0 or cl1 <= 0 or v2 < 0 or v3 < 0 or cl2 < 0 or cl3 < 0:
        raise ValueError(f"model gives a non-positive or negative parameter for this patient: {pk}")
    k10, k12, k13 = cl1 / v1, cl2 / v1, cl3 / v1
    k21 = cl2 / v2 if v2 > 0 else 0.0
    k31 = cl3 / v3 if v3 > 0 else 0.0
    l1, l2, l3 = cube(k10, k12, k13, k21, k31)
    pb = [0.0, 0.0, 0.0]
    if k31 > 0:
        pb[0] = (k21 - l1) * (k31 - l1) / (l1 - l2) / (l1 - l3) / v1
        pb[1] = (k21 - l2) * (k31 - l2) / (l2 - l1) / (l2 - l3) / v1
        pb[2] = (k21 - l3) * (k31 - l3) / (l3 - l2) / (l3 - l1) / v1
    elif l2 > 0:
        pb[0] = (k21 - l1) / (l2 - l1) / v1
        pb[1] = (k21 - l2) / (l1 - l2) / v1
    else:
        pb[0] = 1 / v1
    lams = [l1, l2, l3]
    pinf = [pb[i] / lams[i] if lams[i] > 0 else 0.0 for i in range(3)]
    if ke0 is not None:
        k = float(ke0)
    elif model_ke0 is not None and model_ke0 > 0:
        k = separate_eigenvalues(model_ke0, lams)
    elif tpeak and tpeak > 0:
        k = separate_eigenvalues(ke0_from_tpeak(tpeak, pb, lams), lams)
    else:
        k = 0.0
    tp = tpeak
    if (tp is None) and k > 0:
        tp = effect_site_peak_time(pb, lams, k)
    eb = [0.0] * 4
    einf = [0.0] * 4
    if k > 0:
        for i in range(3):
            if i == 0 or lams[i] > 0:
                eb[i] = pb[i] / (k - lams[i]) * k
                einf[i] = eb[i] / lams[i]
        eb[3] = -eb[0] - eb[1] - eb[2]
        einf[3] = eb[3] / k
    return {
        "params": dict(v1=v1, v2=v2, v3=v3, cl1=cl1, cl2=cl2, cl3=cl3, k10=k10, k12=k12,
                       k13=k13, k21=k21, k31=k31, lambda_1=l1, lambda_2=l2, lambda_3=l3, ke0=k),
        "tPeak": tp if k > 0 else 0.0,
        "ke0": k,
        "lambda3": lams,
        "lambda4": lams + [k],
        "pbolus": pb, "pinf": pinf, "ebolus": eb, "einf": einf,
    }


# --------------------------------------------------------------- covariates
def _rpow(x, y):
    """R's x^y: 0^negative is Inf (so 1/(1 + Inf) = 0 at age 0)."""
    if x == 0 and y < 0:
        return math.inf
    return x ** y


def bmi(weight, height):
    h = height / 100
    return weight / (h * h)


def ffm_al_sallami(weight, height, age, sex):
    b = bmi(weight, height)
    if sex == SEX_MALE:
        mat = 0.88 + (1 - 0.88) / (1 + _rpow(age / 13.4, -12.7))
        return mat * 9270 * weight / (6680 + 216 * b)
    mat = 1.11 + (1 - 1.11) / (1 + _rpow(age / 7.1, -1.1))
    return mat * 9270 * weight / (8780 + 244 * b)


FFM_REFERENCE = ffm_al_sallami(70, 170, 35, SEX_MALE)


def size_factors(weight, height, age, sex, adjust_to_ffm=True, legacy_volume=None, legacy_clearance=None):
    if legacy_volume is None:
        legacy_volume = weight / 70
    if legacy_clearance is None:
        legacy_clearance = legacy_volume
    if adjust_to_ffm:
        vol = ffm_al_sallami(weight, height, age, sex) / FFM_REFERENCE
        return vol, vol ** 0.75
    return legacy_volume, legacy_clearance


def lbm_james(weight, height, sex):
    """James 1976 lean body mass, capped at the formula's peak weight as stanpumpR does."""
    a, b = (1.07, 148) if sex == SEX_FEMALE else (1.10, 128)
    peak = a * height ** 2 / (2 * b)
    w = min(weight, peak)
    return a * w - b * (w / height) ** 2


# --------------------------------------------------------------- latest models
def propofol_eleveld(weight, height, age, sex, adjust_to_ffm=True):
    T = [None, 1.837860e+00, 3.238730e+00, 5.608800e+00, 5.819830e-01, 5.596720e-01,
         1.030460e-01, 1.913070e-01, 3.744220e+00, 2.203300e+00, -1.563300e-02,
         -2.857090e-03, 3.513130e+00, -1.381660e-02, 4.223570e+00, 7.420430e-01,
         2.656420e-01, 3.498850e-01, -3.849270e-01]
    A1V2 = 1
    hm = height / 100
    B = weight / (hm * hm)
    if sex == SEX_MALE:
        FFM = (0.88 + ((1 - 0.88) / (1 + _rpow(age / 13.4, -12.7)))) * 42.92 * weight / (30.93 + B)
        M1F2 = 1
    else:
        FFM = (1.11 + ((1 - 1.11) / (1 + _rpow(age / 7.1, -1.1)))) * 37.99 * weight / (35.98 + B)
        M1F2 = 2
    FFMR = (0.88 + ((1 - 0.88) / (1 + (35 / 13.4) ** -12.7))) * 42.92 * 70 / (30.93 + 70 / (1.7 * 1.7))
    NFFM = FFM / FFMR
    PMW = 40 + age * 52
    PMR = (35 + 40 / 52) * 52
    ME50 = math.exp(T[8])
    MGAM = math.exp(T[9])
    MCL = PMW ** MGAM / (PMW ** MGAM + ME50 ** MGAM)
    RCL = PMR ** MGAM / (PMR ** MGAM + ME50 ** MGAM)
    DCL = MCL / RCL
    PMEW = age * 52 + 40
    PMER = 35 * 52 + 40
    QE50 = math.exp(T[14])
    MQ3 = PMEW / (PMEW + QE50)
    RQ3 = PMER / (PMER + QE50)
    DQ3 = MQ3 / RQ3
    KV2 = math.exp(T[10] * (age - 35))
    KV3 = math.exp(T[13] * age)
    KCL = math.exp(T[11] * age)
    VV50 = math.exp(T[12])
    CV1 = weight / (weight + VV50)
    RV1 = 70 / (70 + VV50)
    M1 = CV1 / RV1
    VCV1 = (A1V2 - 1) * (1 - CV1)
    V1 = math.exp(T[1]) * M1 * (1 + VCV1 * math.exp(T[17]))
    V2 = math.exp(T[2]) * (weight / 70) * KV2
    V3 = math.exp(T[3]) * NFFM * KV3
    M4 = (weight / 70) ** 0.75 * KCL * DCL
    CL1 = math.exp((2 - M1F2) * T[4] + (M1F2 - 1) * T[15]) * M4
    M5 = (V2 / math.exp(T[2])) ** 0.75
    KM5 = 1 + math.exp(T[16]) * (1 - MQ3)
    CL2 = math.exp(T[5] + (A1V2 - 1) * T[18]) * M5 * KM5
    M6 = (V3 / math.exp(T[3])) ** 0.75 * DQ3
    CL3 = math.exp(T[6]) * M6
    return dict(pk=dict(v1=V1, v2=V2, v3=V3, cl1=CL1, cl2=CL2, cl3=CL3), tPeak=1.6,
                reference="Eleveld DJ et al., Br J Anaesth 2018;120(5):942-959. PMID 29661412 "
                          "(tPeak 1.6 min: Schnider 1999, PMID 10360845)")


def remifentanil_eleveld_pk(weight, height, age, sex):
    M1F2 = 1 if sex == SEX_MALE else 2
    T01, T02, T03, T04, T05, T06 = 1.759110, 2.177170, 1.614450, 0.946257, 0.540315, -2.083880
    T07, T08, T09, T10, T11, T12 = 2.878980, -0.00554481, -0.00326985, -0.0315135, 0.4704050, -0.0260496
    ADLT = weight * weight / (weight * weight + T07 * T07)
    AREF = 70 * 70 / (70 * 70 + T07 * T07)
    KMAT = ADLT / AREF
    HT2 = (height / 100) * (height / 100)
    MATM = 0.88 + ((1 - 0.88) / (1 + _rpow(age / 13.4, -12.7)))
    MATF = 1.11 + ((1 - 1.11) / (1 + _rpow(age / 7.1, -1.1)))
    FFMM = MATM * 42.92 * HT2 * weight / (30.93 * HT2 + weight)
    FFMF = MATF * 37.99 * HT2 * weight / (35.98 * HT2 + weight)
    FFMR = 42.92 * (1.7 * 1.7) * 70 / (30.93 * (1.7 * 1.7) + 70)
    bsize = ((2 - M1F2) * FFMM + (M1F2 - 1) * FFMF) / FFMR
    kv1 = math.exp(T08 * (age - 35))
    kv2 = math.exp(T09 * (age - 35))
    kv3 = math.exp(T10 * (age - 35))
    age6 = age ** 6
    PPUB = age6 / (age6 + 12 ** 6)
    ELDY = age6 / (age6 + 45 ** 6)
    ksex = 1 + (M1F2 - 1) * PPUB * (1 - ELDY) * T11
    Wv3 = math.exp(T12 * (weight - 70))
    v1 = math.exp(T01) * bsize * kv1
    v2 = math.exp(T02) * bsize * kv2 * ksex
    v3 = math.exp(T03) * bsize * kv3 * Wv3
    cl1 = math.exp(T04) * bsize ** 0.75 * kv2 * ksex * KMAT
    cl2 = math.exp(T05) * (v2 / math.exp(T02)) ** 0.75 * kv1 * ksex
    cl3 = math.exp(T06) * (v3 / math.exp(T03)) ** 0.75 * kv1
    return dict(v1=v1, v2=v2, v3=v3, cl1=cl1, cl2=cl2, cl3=cl3)


def remifentanil_kim_pk(weight, height, age, sex):
    B = bmi(weight, height)
    FFM = 9.27 * weight / ((6.68 + 0.216 * B) if sex == SEX_MALE else (8.78 + 0.244 * B))
    return dict(v1=4.76 * (weight / 74.5) ** 0.658,
                v2=8.4 * (FFM / 52.3) ** 0.573 - 0.0936 * (age - 37),
                v3=4 - 0.0477 * (age - 37),
                cl1=2.77 * (weight / 74.5) ** 0.336 - 0.0149 * (age - 37),
                cl2=1.94 - 0.028 * (age - 37),
                cl3=0.197)


def remifentanil_latest(weight, height, age, sex, adjust_to_ffm=True):
    ref_e = "Eleveld DJ et al., Anesthesiology 2017;126(6):1005-1018. PMID 28509794"
    ref_k = "Kim TK et al., Anesthesiology 2017;126(6):1019-1032. PMID 28509796"
    if bmi(weight, height) >= 30 and age >= REMIFENTANIL_KIM_MIN_AGE:
        kim = remifentanil_kim_pk(weight, height, age, sex)
        bad = [k for k, v in kim.items() if v <= 0]
        if not bad:
            return dict(pk=kim, tPeak=1.6, reference=ref_k, branch="kim2017")
        ref_e += f" (Kim's obesity model gives non-positive {', '.join(b.upper() for b in bad)}; Eleveld used)"
    return dict(pk=remifentanil_eleveld_pk(weight, height, age, sex), tPeak=1.6, reference=ref_e,
                branch="eleveld2017")


def sufentanil_gepts(weight, height, age, sex, adjust_to_ffm=True):
    vf, cf = size_factors(weight, height, age, sex, adjust_to_ffm, legacy_volume=1)
    return dict(pk=dict(v1=14.3 * vf, v2=63.1 * vf, v3=261.6 * vf, cl1=0.92 * cf, cl2=1.55 * cf,
                        cl3=0.33 * cf), tPeak=5.6,
                reference="Gepts E et al., Anesthesiology 1995;83(6):1194-1204. PMID 8533912 "
                          "(tPeak 5.6 min, Shafer & Varvel 1991)")


def remimazolam_eleveld(weight, height, age, sex, adjust_to_ffm=True):
    vf, cf = size_factors(weight, height, age, sex, adjust_to_ffm, legacy_clearance=(weight / 70) ** 0.75)
    fv3_age = math.exp(7.31 / 1000 * (age - 35))
    fcl1_sex, fv3_sex = (math.exp(16.3 / 100), math.exp(28.7 / 100)) if sex == SEX_FEMALE else (1.0, 1.0)
    v1, v2 = 4.31 * vf, 12.3 * vf
    v3 = 18.6 * vf * fv3_age * fv3_sex
    return dict(pk=dict(v1=v1, v2=v2, v3=v3, cl1=1.12 * cf * fcl1_sex, cl2=1.45 * (v2 / 12.3) ** 0.75,
                        cl3=0.298 * (v3 / 18.6) ** 0.75),
                model_ke0=math.exp(-1.20976), tPeak=None,
                reference="Eleveld DJ et al., Br J Anaesth 2025;135(1):206-217. PMID 40312166")


# --------------------------------------------------------------- classic models
def remimazolam_eleveld_paper(weight, height, age, sex, adjust_to_ffm=True, opioids=False):
    """Eleveld 2025 remimazolam exactly as the paper prints it for TCI.

    Source: Eleveld DJ et al., Br J Anaesth 2025;135(1):206-217, doi 10.1016/j.bja.2025.02.038,
    PMID 40312166 (free full text PMC12597572): the "simplified equations" on p. 211, which are
    Table 1 with the covariate terms written out (reference: 70 kg, 35 y, male, no opioids,
    normal hepatic function):

        VSIZ = WGT/70                      CSIZ = (WGT/70)^0.75
        KAV3 = 0.00730817 (AGE - 35)       KSV3 = 0.287037 (female)
        KSCL = 0.162802 (female)           KOCL = -0.139340 (opioids present)
        V1 = VSIZ 4.30730   V2 = VSIZ 12.2994   V3 = VSIZ 18.6411 exp(KAV3 + KSV3)
        CL = CSIZ 1.11977 exp(KSCL + KOCL)
        Q2 = VSIZ^0.75 1.45260             Q3 = (V3/18.6411)^0.75 0.297838
        ke0 = 0.298269 /min   (the MOAA/S effect site; the BIS effect site, 0.145/min, is a
                               pharmacodynamic parameter and lives in tci_pd.py)

    Differences from `remimazolam_eleveld` (the stanpumpR port kept above): that one scales
    volumes and clearance by fat-free mass relative to a 70 kg, 170 cm, 35 y man and has no
    opioid term; the paper scales by total body weight (the authors did not test fat-free
    mass because height was missing for part of the data). `height` is therefore unused here.
    The Pugh-Child > 8 term on V3 (x exp(0.824)) is not offered.
    `adjust_to_ffm` is accepted for the common signature and ignored.
    """
    female = sex == SEX_FEMALE
    vsiz = weight / 70.0
    csiz = vsiz ** 0.75
    kav3 = 0.00730817 * (age - 35)
    ksv3 = 0.287037 if female else 0.0
    kscl = 0.162802 if female else 0.0
    kocl = -0.139340 if opioids else 0.0
    v1 = vsiz * 4.30730
    v2 = vsiz * 12.2994
    v3 = vsiz * 18.6411 * math.exp(kav3 + ksv3)
    return dict(pk=dict(v1=v1, v2=v2, v3=v3, cl1=csiz * 1.11977 * math.exp(kscl + kocl),
                        cl2=vsiz ** 0.75 * 1.45260, cl3=(v3 / 18.6411) ** 0.75 * 0.297838),
                model_ke0=0.298269, tPeak=None, opioids=bool(opioids),
                reference="Eleveld DJ et al., Br J Anaesth 2025;135(1):206-217, PMID 40312166: "
                          "simplified TCI equations p. 211 (Table 1), sized by WGT/70"
                          + (", opioids present (CL x exp(-0.139340))" if opioids else ", no opioids"))


def remimazolam_zhou(weight, height, age, sex, adjust_to_ffm=True):
    """Zhou 2020 remimazolam, for the simulator's comparison curve only (SIM_ONLY_MODELS).

    Source: Zhou J et al., J Clin Anesth 2020;66:109899, doi 10.1016/j.jclinane.2020.109899,
    PMID 32585566. Table 2 (per 70 kg, total weight; exponent 0.75 on clearances, 1 on
    volumes): CL 61.6 L/h, V1 2.92 L, Q 22.9 L/h with the 19.1 L compartment, Q 69.6 L/h with
    the 9.81 L compartment, female CL +11 %. Table 3: keo 8.08 /h (a BIS effect site),
    x 1.17 when BMI > 25.
    Not applied: the "Asian" factor on keo (x 0.520; the configuration has no such field),
    ASA 3 on V1/V2, extracorporeal circulation, and the time-dependent fall in CL (IT50
    31.5 h; about 1 % at 6 h, 6 % at 12 h), which the linear engine cannot carry.
    The values were checked against two independent transcriptions of the paper's tables
    (stanpumpR papers/digests/PMID_32585566.md, read from the PDF page images; and
    vitaldb/tivatci), not against the PDF itself - see docs/pkpd-model-verification.md.
    The compartment order is the engine's (fast one second): V2 9.81 L, V3 19.1 L.
    """
    f = weight / 70.0
    ke0 = 8.08 / 60.0
    if bmi(weight, height) > 25:
        ke0 *= 1.17
    return dict(pk=dict(v1=2.92 * f, v2=9.81 * f, v3=19.1 * f,
                        cl1=61.6 / 60.0 * f ** 0.75 * (1.11 if sex == SEX_FEMALE else 1.0),
                        cl2=69.6 / 60.0 * f ** 0.75, cl3=22.9 / 60.0 * f ** 0.75),
                model_ke0=ke0, tPeak=None,
                reference="Zhou J et al., J Clin Anesth 2020;66:109899, PMID 32585566: Tables 2-3 "
                          "(keo 8.08/h is a BIS effect site; Asian, ASA 3, EC and time terms not applied)")


def propofol_schnider_pk(weight, height, age, sex):
    lbm = lbm_james(weight, height, sex)
    return dict(v1=4.27, v2=18.9 - 0.391 * (age - 53), v3=238.0,
                cl1=1.89 + 0.0456 * (weight - 77) - 0.0681 * (lbm - 59) + 0.0264 * (height - 177),
                cl2=1.29 - 0.024 * (age - 53), cl3=0.836)


def propofol_schnider(weight, height, age, sex, adjust_to_ffm=True):
    return dict(pk=propofol_schnider_pk(weight, height, age, sex), ke0_fixed=0.456, tPeak=None,
                reference="Schnider TW et al., Anesthesiology 1998;88:1170-1182, PMID 9605675; "
                          "ke0 0.456/min, Schnider 1999, PMID 10360845 (fixed, as commercial pumps)")


def propofol_schnider_tpeak(weight, height, age, sex, adjust_to_ffm=True):
    return dict(pk=propofol_schnider_pk(weight, height, age, sex), tPeak=1.6,
                reference="Schnider TW et al., Anesthesiology 1998;88:1170-1182, PMID 9605675; "
                          "ke0 solved from tPeak 1.6 min (STANPUMP/stanpumpR; Absalom 2009, PMID 19520702)")


# Marsh 1991 as the Diprifusor runs it: V1 0.228 L/kg and Gepts' micro-rate
# constants with Marsh's k12 0.112 (Gepts printed 0.114). Printed this way in
# Miller's Anesthesia 10e Table 23.6 and Noh, TCI 3rd ed. p.356 Table 9, and in
# Asan Pump 2.1.5 "1% LCT propofol.ini" [Marsh] (whose V2 and CL2 lines use
# Gepts' 0.114 while its k12 line says 0.112; 0.112 is used here).
MARSH_K = dict(k10=0.119, k12=0.112, k13=0.0419, k21=0.055, k31=0.0033)


def propofol_marsh_pk(weight):
    v1 = 0.228 * weight
    k = MARSH_K
    return dict(v1=v1, v2=k["k12"] * v1 / k["k21"], v3=k["k13"] * v1 / k["k31"],
                cl1=k["k10"] * v1, cl2=k["k12"] * v1, cl3=k["k13"] * v1)


def propofol_marsh(weight, height, age, sex, adjust_to_ffm=True):
    return dict(pk=propofol_marsh_pk(weight), ke0_fixed=1.21, tPeak=None,
                reference="Modified Marsh: Marsh B et al., Br J Anaesth 1991;67:41-48, PMID 1859758 "
                          "(micro-constants per Miller 10e Table 23.6); ke0 1.21/min (tPeak 1.6 min), "
                          "Struys 2000, PMID 10691226")


def propofol_marsh_diprifusor(weight, height, age, sex, adjust_to_ffm=True):
    return dict(pk=propofol_marsh_pk(weight), ke0_fixed=0.26, tPeak=None,
                reference="Marsh B et al., Br J Anaesth 1991;67:41-48, PMID 1859758, as the Diprifusor "
                          "and Asan Pump [Marsh] run it: ke0 0.26/min (Miller 10e Table 23.6; Noh 3rd ed. "
                          "p.356; Asan Pump 1% LCT propofol.ini)")


def remimazolam_schuttler(weight, height, age, sex, adjust_to_ffm=True):
    """Schuttler 2020 as Asan Pump 2.1.5 Remimazolam.ini [Schuttler-Eisenried model] runs it.

    V1 4.7 L per 75 kg (also Miller 10e Table 23.4); V2, V3 and the clearances
    fixed; ke0 0.27/min as in the ini (the abstract's t1/2ke0 2.7 min would give
    0.257). Developed in healthy men aged 20-38 y, 64-99 kg; no age or sex terms.
    """
    return dict(pk=dict(v1=4.7 * weight / 75.0, v2=14.5, v3=15.5, cl1=1.14, cl2=1.04, cl3=0.19),
                ke0_fixed=0.27, tPeak=None,
                reference="Schuttler J et al., Anesthesiology 2020;132:636-651, PMID 31972655; "
                          "parameters and ke0 0.27/min as in Asan Pump 2.1.5 Remimazolam.ini; "
                          "V1 4.7 L/75 kg per Miller 10e Table 23.4")


def remifentanil_minto(weight, height, age, sex, adjust_to_ffm=True):
    lbm = lbm_james(weight, height, sex)
    return dict(pk=dict(v1=5.1 - 0.0201 * (age - 40) + 0.072 * (lbm - 55),
                        v2=9.82 - 0.0811 * (age - 40) + 0.108 * (lbm - 55),
                        v3=5.42,
                        cl1=2.6 - 0.0162 * (age - 40) + 0.0191 * (lbm - 55),
                        cl2=2.05 - 0.0301 * (age - 40),
                        cl3=0.076 - 0.00113 * (age - 40)),
                model_ke0=0.595 - 0.007 * (age - 40), tPeak=None,
                reference="Minto CF et al., Anesthesiology 1997;86:10-23, PMID 9009935; "
                          "ke0 = 0.595 - 0.007 (age - 40)")


MODELS = {
    # key: (drug, function, group, label)
    "propofol:eleveld": ("propofol", propofol_eleveld, "latest", "Propofol Eleveld 2018"),
    "remifentanil:eleveld": ("remifentanil", remifentanil_latest, "latest", "Remifentanil Eleveld 2017 / Kim 2017 (BMI>=30)"),
    "sufentanil:gepts": ("sufentanil", sufentanil_gepts, "latest", "Sufentanil Gepts 1995"),
    # listed before remimazolam:eleveld so that it is the first (default) remimazolam model in F2
    "remimazolam:eleveld-paper": ("remimazolam", remimazolam_eleveld_paper, "paper",
                                  "Remimazolam Eleveld 2025 (논문식, 체중 기준)"),
    "remimazolam:eleveld": ("remimazolam", remimazolam_eleveld, "latest", "Remimazolam Eleveld 2025 (FFM 기준)"),
    "propofol:schnider": ("propofol", propofol_schnider, "classic", "Propofol Schnider (ke0 0.456)"),
    "propofol:schnider-tpeak": ("propofol", propofol_schnider_tpeak, "classic", "Propofol Schnider (tPeak 1.6)"),
    "propofol:marsh": ("propofol", propofol_marsh, "classic", "Propofol modified Marsh (ke0 1.21)"),
    "propofol:marsh-diprifusor": ("propofol", propofol_marsh_diprifusor, "classic", "Propofol Marsh / Diprifusor (ke0 0.26)"),
    "remifentanil:minto": ("remifentanil", remifentanil_minto, "classic", "Remifentanil Minto 1997"),
    "remimazolam:schuttler": ("remimazolam", remimazolam_schuttler, "classic", "Remimazolam Schuttler 2020 (Asan Pump)"),
    "remimazolam:zhou": ("remimazolam", remimazolam_zhou, "compare", "Remimazolam Zhou 2020 (시뮬레이터 비교용)"),
}

# models that take the "opioids present" switch (Eleveld 2025: CL x exp(-0.139340))
OPIOID_MODELS = frozenset({"remimazolam:eleveld-paper"})
# models drawn by the simulator (pkpd.html) only: not in the F2 list, refused as a pump configuration
SIM_ONLY_MODELS = frozenset({"remimazolam:zhou"})

# the model stanpumpR's API runs for each drug (so the HTTP backend matches)
API_DEFAULT_MODEL = {"propofol": "propofol:eleveld", "remifentanil": "remifentanil:eleveld",
                     "sufentanil": "sufentanil:gepts", "remimazolam": "remimazolam:eleveld"}


def base_units(drug):
    ng = DRUG_LIBRARY[drug]["conc"] == "ng"
    return ("mcg", "ng/mL") if ng else ("mg", "mcg/mL")


def resolve_model(key, weight, height, age, sex, adjust_to_ffm=True, opioids=False):
    """Model key + patient -> kinetics dict used by the engine.

    `opioids` only reaches the models in OPIOID_MODELS; the others ignore it."""
    if key not in MODELS:
        raise KeyError(f"unknown model {key!r}; choose one of {', '.join(MODELS)}")
    drug, fn, group, label = MODELS[key]
    if key in OPIOID_MODELS:
        m = fn(weight, height, age, sex, adjust_to_ffm, opioids=bool(opioids))
    else:
        m = fn(weight, height, age, sex, adjust_to_ffm)
    if "ke0_fixed" in m:
        K = build_kinetics(m["pk"], tpeak=None, ke0=m["ke0_fixed"])
    else:
        K = build_kinetics(m["pk"], tpeak=m.get("tPeak"), model_ke0=m.get("model_ke0"))
    mass, conc = base_units(drug)
    K.update(drug=drug, key=key, group=group, label=label, reference=m["reference"],
             massUnits=mass, concentrationUnits=conc, opioids=bool(m.get("opioids", False)))
    return K


def kinetics_from_parameters(params, tpeak, drug="propofol"):
    """Inject a full parameter set (as the API's response.model.parameters) - for tests."""
    K = build_kinetics(params, tpeak=tpeak, ke0=params["ke0"])
    K["tPeak"] = tpeak if K["ke0"] > 0 else 0.0
    mass, conc = base_units(drug)
    K.update(drug=drug, key=f"{drug}:injected", group="injected", label="injected",
             reference="injected", massUnits=mass, concentrationUnits=conc)
    return K
