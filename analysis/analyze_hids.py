"""
Analysis for "Hardened but Not Dependable?" (Section IV-E of the paper draft).

Input : results directory written by orchestrator_hids.py (<run_id>.jsonl logs + run_manifest.json)
Output: <out>/run_metrics.csv, cell_summary.csv, gates.csv, hypotheses.csv, analysis_report.md

Usage : python analyze_hids.py results_hids --out analysis_out [--traffic_report traffic_report.json]
                               [--tau 0.03] [--delta_ms 0.5] [--delta_outage_s 2.0] [--boot 10000]

Definitions (all fixed here, before any real data is seen)
  States    Healthy [0, W), Under-fault [W, W+20), Recovering [W+20, end). Elapsed time is measured from the first
            logged request of the run (clock-independent). W = warm-up from the manifest (30 s in the grid).
            No-fault runs use the SAME three windows, so the state structure is identical for every run.
  Eq. 2     P = sum_s pi_s * A_s * F_s, with one cycle per run (p_s = 1), so pi_s = mu_s / sum_j mu_j with
            mu = (W, 20, window - W - 20).  A_s = share of requests answered with HTTP 200 in state s,
            F_s = class-weighted F1 over the answered requests of state s (0 if none answered).
  P_rec     same, with F_s replaced by macro recall over the four attack classes (sensitivity analysis).
  F1, rec   run-level (whole run) weighted F1 / attack-class macro recall over answered requests. H2 is tested on these,
            NOT on P: P = A*F is multiplicative, so a fault x attack interaction on P appears even when fault acts only on A
            and attack only on F.
  Hardened  M2, M4 (PGD-AT).  Standard M1, M3.  Architectures: DNN = M1, M2; Transformer = M3, M4.

PLACEHOLDERS CHOSEN BY THE ANALYST-ASSISTANT, NOT BY THE PAPER (justify or replace before submission):
  --tau 0.03        Gate 1 tolerance on |served accuracy - offline accuracy| (an additional 2-standard-error allowance is used)
  --delta_ms 0.5    equivalence margin for H4 on median latency (ms)
  --delta_outage_s  equivalence margin for H4 on outage duration (s)
  --delta_f1 0.01   smallest F1 / availability change treated as practically relevant in H2 (a statistically detectable but smaller
                    interaction is reported as negligible; replicates replay identical traffic, so within-cell variance is tiny)
"""
import argparse, glob, json, math, os, re, sys
from datetime import datetime
import numpy as np
import pandas as pd
from scipy import stats

CLASSES = ["BENIGN", "Brute Force", "DoS/DDoS", "PortScan", "Other"]
ATTACK_CLASSES = CLASSES[1:]
ARCH = {"M1": "DNN", "M2": "DNN", "M3": "TF", "M4": "TF"}
HARD = {"M1": 0, "M2": 1, "M3": 0, "M4": 1}
U_DUR = 20.0
RUN_RE = re.compile(r"^(M\d)_(none|podkill_all)_(none|fgsm|pgd|cw)_rep(\d+)$")

ap = argparse.ArgumentParser()
ap.add_argument("results")
ap.add_argument("--out", default="analysis_out")
ap.add_argument("--traffic_report", default=None)
ap.add_argument("--tau", type=float, default=0.03)
ap.add_argument("--delta_ms", type=float, default=0.5)
ap.add_argument("--delta_outage_s", type=float, default=2.0)
ap.add_argument("--delta_f1", type=float, default=0.01)
ap.add_argument("--boot", type=int, default=10000)
ap.add_argument("--seed", type=int, default=0)
args = ap.parse_args()
RNG = np.random.default_rng(args.seed)
os.makedirs(args.out, exist_ok=True)


# ----------------------------------------------------------------------------------------------- per-run metrics
def ts(s): return datetime.fromisoformat(s)


def wf1_and_recall(rows):
    """class-weighted F1 and attack-class macro recall over answered rows"""
    tp = dict.fromkeys(CLASSES, 0); fp = dict.fromkeys(CLASSES, 0); sup = dict.fromkeys(CLASSES, 0)
    for r in rows:
        t, p = r["true_label"], r["predicted_label"]
        sup[t] += 1
        if p == t: tp[t] += 1
        elif p in fp: fp[p] += 1
    f1 = {}
    for c in CLASSES:
        pr = tp[c] / (tp[c] + fp[c]) if tp[c] + fp[c] else 0.0
        rc = tp[c] / sup[c] if sup[c] else 0.0
        f1[c] = 2 * pr * rc / (pr + rc) if pr + rc else 0.0
    n = sum(sup.values())
    wf1 = sum(f1[c] * sup[c] for c in CLASSES) / n if n else 0.0
    rec = [tp[c] / sup[c] for c in ATTACK_CLASSES if sup[c]]
    return wf1, (float(np.mean(rec)) if rec else 0.0)


def state_reward(rows):
    """A_s, F1_s, recall_s, effective accuracy for the rows of one state"""
    if not rows: return None
    ok = [r for r in rows if r.get("http_status") == 200]
    A = len(ok) / len(rows)
    wf1, rec = wf1_and_recall(ok) if ok else (0.0, 0.0)
    corr = sum(1 for r in ok if r["predicted_label"] == r["true_label"])
    return dict(n=len(rows), A=A, F=wf1, R=rec, eff=corr / len(rows))


def analyse_run(fp, man):
    run_id = os.path.basename(fp)[:-6]
    m = RUN_RE.match(run_id)
    if not m: return None
    model, fault, attack, rep = m.group(1), m.group(2), m.group(3), int(m.group(4))
    rows = [json.loads(l) for l in open(fp, encoding="utf-8") if l.strip()]
    if not rows: return None
    idx = [r["idx"] for r in rows]
    if idx != list(range(len(rows))):
        print(f"[WARN] {run_id}: idx not consecutive 0..N-1 (log integrity); run skipped"); return None
    t0 = ts(rows[0]["timestamp"])
    for r in rows: r["_e"] = (ts(r["timestamp"]) - t0).total_seconds()
    meta = man.get("runs", {}).get(run_id, {})
    W = float(meta.get("warmup_s", 30)); T = float(meta.get("window_s", 420))
    mu = np.array([W, U_DUR, max(T - W - U_DUR, 1.0)]); pi = mu / mu.sum()
    sel = [[r for r in rows if r["_e"] < W],
           [r for r in rows if W <= r["_e"] < W + U_DUR],
           [r for r in rows if r["_e"] >= W + U_DUR]]
    sr = [state_reward(s) for s in sel]
    if any(s is None for s in sr):
        print(f"[WARN] {run_id}: an empty state window (window {T}s too short?); run skipped"); return None
    P_f1 = float(sum(pi[i] * sr[i]["A"] * sr[i]["F"] for i in range(3)))
    P_rec = float(sum(pi[i] * sr[i]["A"] * sr[i]["R"] for i in range(3)))
    P_eff = float(sum(pi[i] * sr[i]["eff"] for i in range(3)))
    ok = [r for r in rows if r.get("http_status") == 200]
    bad = [r for r in rows if r.get("http_status") != 200]
    wf1, rec = wf1_and_recall(ok) if ok else (0.0, 0.0)
    outage, first_bad_e, fail_in_rec = 0.0, np.nan, 0
    if bad:
        first_bad_e = bad[0]["_e"]
        j = rows.index(bad[0])
        rec_row = next((r for r in rows[j:] if r.get("http_status") == 200), None)
        outage = (rec_row["_e"] - bad[0]["_e"]) if rec_row else float("inf")
        fail_in_rec = sum(1 for r in bad if r["_e"] >= W + U_DUR)
    lat = [r["latency_ms"] for r in ok if "latency_ms" in r]
    corr = sum(1 for r in ok if r["predicted_label"] == r["true_label"])
    return dict(run_id=run_id, model=model, arch=ARCH[model], hardened=HARD[model], fault=fault, attack=attack, rep=rep,
                n_requests=len(rows), n_answered=len(ok), availability=len(ok) / len(rows), outage_s=outage,
                first_fail_elapsed_s=first_bad_e, failures_after_underfault_window=fail_in_rec,
                accuracy_answered=corr / len(ok) if ok else 0.0, eff_accuracy=corr / len(rows),
                wF1=wf1, attack_recall=rec, P_F1=P_f1, P_recall=P_rec, P_eff=P_eff,
                A_H=sr[0]["A"], A_U=sr[1]["A"], A_R=sr[2]["A"], F_H=sr[0]["F"], F_U=sr[1]["F"], F_R=sr[2]["F"],
                lat_median_ms=float(np.median(lat)) if lat else np.nan,
                lat_p95_ms=float(np.percentile(lat, 95)) if lat else np.nan)


man_path = os.path.join(args.results, "run_manifest.json")
man = json.load(open(man_path)) if os.path.exists(man_path) else {"runs": {}}
runs = [analyse_run(fp, man) for fp in sorted(glob.glob(os.path.join(args.results, "*.jsonl")))]
runs = [r for r in runs if r]
if not runs: sys.exit("No usable runs found.")
D = pd.DataFrame(runs)
D.to_csv(os.path.join(args.out, "run_metrics.csv"), index=False)


# ----------------------------------------------------------------------------------------------- statistics helpers
def holm(p):
    p = np.asarray(p, float); n = len(p); order = np.argsort(p); adj = np.empty(n); run = 0.0
    for rank, i in enumerate(order):
        run = max(run, (n - rank) * p[i]); adj[i] = min(1.0, run)
    return adj


def welch(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    if len(x) < 2 or len(y) < 2: return np.nan, np.nan
    if np.var(x, ddof=1) == 0 and np.var(y, ddof=1) == 0:
        return (np.inf if x.mean() != y.mean() else 0.0), (0.0 if x.mean() != y.mean() else 1.0)
    t, p = stats.ttest_ind(x, y, equal_var=False)
    return float(t), float(p)


def boot(fn, groups, level=0.95):
    """percentile CI of fn(*group_means) where each group is resampled with replacement"""
    groups = [np.asarray(g, float) for g in groups]
    if any(len(g) == 0 for g in groups): return np.nan, np.nan
    draws = np.empty(args.boot)
    for b in range(args.boot):
        draws[b] = fn(*[g[RNG.integers(0, len(g), len(g))].mean() for g in groups])
    a = (1 - level) / 2
    return float(np.quantile(draws, a)), float(np.quantile(draws, 1 - a))


def dm(df, **kw):
    for k, v in kw.items(): df = df[df[k] == v]
    return df


def two_way(df, y, a, b, block=None):
    """Interaction test of an a x b layout (optionally with a block factor as additive fixed effect).
    Returns the classical nested-model F (and p) plus a WILD-BOOTSTRAP p that keeps each cell's own variance
    (the classical F is liberal when cell variances differ and n per cell is 3). eta2 = partial eta-squared."""
    cols_ = [y, a, b] + ([block] if block else [])
    d = df[cols_].dropna()
    la, lb = sorted(d[a].unique()), sorted(d[b].unique())
    if len(la) < 2 or len(lb) < 2: return dict(F=np.nan, p=np.nan, p_classical=np.nan, eta2=np.nan, df1=np.nan, df2=np.nan, n=len(d))
    yv = d[y].to_numpy(float)

    def design(inter):
        c = [np.ones(len(d))]
        c += [(d[a] == v).to_numpy(float) for v in la[1:]]
        c += [(d[b] == v).to_numpy(float) for v in lb[1:]]
        if block: c += [(d[block] == v).to_numpy(float) for v in sorted(d[block].unique())[1:]]
        if inter: c += [((d[a] == u) & (d[b] == v)).to_numpy(float) for u in la[1:] for v in lb[1:]]
        return np.column_stack(c)

    Xa, Xf = design(False), design(True)
    def proj(X):
        return X @ np.linalg.pinv(X)
    Ha, Hf = proj(Xa), proj(Xf)
    n = len(d); I = np.eye(n)
    ra, rf = np.linalg.matrix_rank(Xa), np.linalg.matrix_rank(Xf)
    df1, df2 = rf - ra, n - rf
    if df2 <= 0 or df1 <= 0: return dict(F=np.nan, p=np.nan, p_classical=np.nan, eta2=np.nan, df1=df1, df2=df2, n=n)
    def stat(Y):                       # Y: (m, n) responses
        sa = np.einsum("ij,ij->i", Y @ (I - Ha), Y); sf = np.einsum("ij,ij->i", Y @ (I - Hf), Y)
        ss_int = np.maximum(sa - sf, 0.0)
        with np.errstate(divide="ignore", invalid="ignore"):
            F = np.where(sf < 1e-12, np.where(ss_int > 1e-12, np.inf, 0.0), (ss_int / df1) / (sf / df2))
        return F, ss_int, sf
    F0, ss0, sf0 = stat(yv[None, :]); F0 = float(F0[0]); ss_int, s_full = float(ss0[0]), float(sf0[0])
    p_cl = 0.0 if np.isinf(F0) else float(stats.f.sf(F0, df1, df2)) if F0 > 0 else 1.0
    # wild bootstrap under the additive model, residuals from the full (cell-mean) model, Rademacher weights
    B = 2000
    e_full = (I - Hf) @ yv; fit_add = Ha @ yv
    W = RNG.choice([-1.0, 1.0], size=(B, n))
    Fb, _, _ = stat(fit_add[None, :] + W * e_full[None, :])
    p_w = float((np.sum(Fb >= F0 - 1e-12) + 1) / (B + 1)) if np.isfinite(F0) else 0.0
    eta2 = ss_int / (ss_int + s_full) if (ss_int + s_full) > 0 else 0.0
    return dict(F=F0, p=p_w, p_classical=p_cl, eta2=float(eta2), df1=int(df1), df2=int(df2), n=n)


def contrast_test(groups, weights):
    """t-test of sum_k w_k * mean_k with a Welch-Satterthwaite standard error (robust to unequal cell variances)."""
    est, var, num, den = 0.0, 0.0, 0.0, 0.0
    for g, w in zip(groups, weights):
        g = np.asarray(g, float)
        if len(g) < 2: return float("nan"), float("nan"), float("nan")
        est += w * g.mean(); v = w * w * g.var(ddof=1) / len(g); var += v; den += v * v / (len(g) - 1)
    if var == 0: return est, float("nan"), (0.0 if est != 0 else 1.0)
    df = var * var / den if den > 0 else float("nan")
    t = est / math.sqrt(var)
    return est, float(df), float(2 * stats.t.sf(abs(t), df))


def blocked_gain(dh, ds, metric, block="attack"):
    """Stratified difference: mean over blocks of (mean hardened - mean standard), bootstrap CI resampling inside each
    (group, block) cell, and the t-test of the 'hardened' coefficient in OLS with block fixed effects."""
    blocks = sorted(set(dh[block]) & set(ds[block]))
    if not blocks: return dict(gain=np.nan, ci_lo=np.nan, ci_hi=np.nan, p=np.nan, n="0/0")
    H_ = [dh[dh[block] == b][metric].to_numpy(float) for b in blocks]
    S_ = [ds[ds[block] == b][metric].to_numpy(float) for b in blocks]
    gain = float(np.mean([h.mean() for h in H_]) - np.mean([x.mean() for x in S_]))
    draws = np.empty(args.boot)
    for k in range(args.boot):
        draws[k] = np.mean([h[RNG.integers(0, len(h), len(h))].mean() for h in H_]) - np.mean([x[RNG.integers(0, len(x), len(x))].mean() for x in S_])
    lo, hi = float(np.quantile(draws, .025)), float(np.quantile(draws, .975))
    B_ = len(blocks)
    _, _, p = contrast_test(H_ + S_, [1.0 / B_] * B_ + [-1.0 / B_] * B_)
    return dict(gain=gain, ci_lo=lo, ci_hi=hi, p=p, n=f"{sum(map(len, H_))}/{sum(map(len, S_))}")


def fmt(x, nd=4):
    if x is None or (isinstance(x, float) and (math.isnan(x))): return "n/a"
    if isinstance(x, float) and math.isinf(x): return "inf"
    return f"{x:.{nd}f}" if isinstance(x, (float, np.floating)) else str(x)


def md_table(df, nd=4):
    cols = list(df.columns)
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join(["---"] * len(cols)) + "|"]
    for _, r in df.iterrows(): out.append("| " + " | ".join(fmt(r[c], nd) if not isinstance(r[c], str) else r[c] for c in cols) + " |")
    return "\n".join(out)


REPORT = []
def say(s=""): REPORT.append(s)


# ----------------------------------------------------------------------------------------------- coverage
n_runs = len(D)
cells = D.groupby(["model", "fault", "attack"]).size()
say("# Analysis report (generated; numbers are data-derived, wording of verdicts is mechanical)")
say(f"\nRuns analysed: **{n_runs}** of 96 planned. Cells with fewer than 3 replicates: "
    f"{int((cells < 3).sum())} of {len(cells)} present ({96 // 3 - len(cells)} cells absent).")
say(f"Models present: {', '.join(sorted(D.model.unique()))}.")
if n_runs < 96:
    say("\n> PARTIAL GRID: every contrast below uses only the runs present; contrasts that need absent models are skipped.")
say("\n> Replicates replay the SAME 1,000-request traffic sample. Between-replicate variance therefore reflects serving-layer "
    "timing and fault effects, not sampling of new traffic; inference generalises to repeated deployments of this workload, "
    "not to other traffic.")

# ----------------------------------------------------------------------------------------------- cell summary
agg = {"availability": ["mean", "std"], "outage_s": ["mean", "std"], "wF1": ["mean", "std"], "attack_recall": ["mean"],
       "P_F1": ["mean", "std"], "P_recall": ["mean"], "lat_median_ms": ["mean", "std"], "rep": ["count"]}
S = D.groupby(["model", "fault", "attack"]).agg(agg)
S.columns = ["_".join(c) for c in S.columns]
S = S.reset_index().rename(columns={"rep_count": "n"})
S.to_csv(os.path.join(args.out, "cell_summary.csv"), index=False)

# ----------------------------------------------------------------------------------------------- sanity + gates
gates = []
nf = dm(D, fault="none")
for m, g in nf.groupby("model"):
    gates.append(dict(gate="Gate 2: no-fault availability >= 0.99", model=m, value=float(g.availability.min()),
                      threshold=0.99, passed=bool(g.availability.min() >= 0.99), note=f"min over {len(g)} no-fault runs"))
pk = dm(D, fault="podkill_all")
for m, g in pk.groupby("model"):
    gates.append(dict(gate="Sanity: pod-kill produces an outage", model=m, value=float((g.outage_s > 0).mean()),
                      threshold=1.0, passed=bool((g.outage_s > 0).all()), note="share of pod-kill runs with outage_s > 0"))
    late_runs = int((g.failures_after_underfault_window > 0).sum())
    gates.append(dict(gate="Info: stray failures after the Under-fault window", model=m, value=float(late_runs), threshold=np.nan,
                      passed="INFO", note=f"{late_runs} of {len(g)} pod-kill runs had a failed request after the fault window (stray stalls, not recovery)"))
    gates.append(dict(gate="Sanity: first failure near scheduled fault time", model=m,
                      value=float(g.first_fail_elapsed_s.median()), threshold=np.nan,
                      passed=bool(g.first_fail_elapsed_s.dropna().between(28, 36).all()),
                      note="median first-failure elapsed s (expected about warm-up + 1..3 s); pass if all in [28, 36]"))
for m, g in D.groupby("model"):
    nr = int(np.isinf(g.outage_s).sum())
    gates.append(dict(gate="Sanity: every run recovered", model=m, value=float(nr), threshold=0.0, passed=bool(nr == 0),
                      note="runs whose service never answered again after the first failure (such runs are excluded from outage statistics)"))
for m, g in nf.groupby("model"):
    k = int((g.availability < 1).sum())
    gates.append(dict(gate="Info: stray failures in no-fault runs", model=m, value=float(k), threshold=np.nan, passed="INFO",
                      note=f"{k} of {len(g)} no-fault runs had at least one failed request (check whether it is a lone stalled request)"))
if args.traffic_report and os.path.exists(args.traffic_report):
    rep = json.load(open(args.traffic_report))["files"]
    for (m, a), g in nf.groupby(["model", "attack"]):
        if a == "none":
            offline = next((v["clean_acc_on_sample"] for v in rep.values() if v["model"] == m), np.nan)
        else:
            offline = next((v["acc_on_file"] for k, v in rep.items() if v["model"] == m and v["attack"] == a), np.nan)
        served = float(g.accuracy_answered.mean()); n_eff = float(g.n_answered.mean())
        se = math.sqrt(max(offline * (1 - offline), 1e-6) / n_eff) if not math.isnan(offline) else np.nan
        tol = max(args.tau, 2 * se) if not math.isnan(se) else np.nan
        gates.append(dict(gate="Gate 1 (serving part): served vs offline accuracy", model=f"{m}/{a}", value=abs(served - offline),
                          threshold=tol, passed=bool(abs(served - offline) <= tol) if not math.isnan(tol) else False,
                          note=f"served {served:.4f} vs offline {offline:.4f}; tol = max(tau={args.tau}, 2 SE)"))
else:
    say("\n> Gate 1 (serving part) skipped: pass --traffic_report to compare served with offline accuracy. "
        "The offline-ranking part of Gate 1 is not recomputed here.")
G = pd.DataFrame(gates)
G.to_csv(os.path.join(args.out, "gates.csv"), index=False)
say("\n## Gates and sanity checks\n")
say(md_table(G.assign(passed=G.passed.map(lambda v: v if isinstance(v, str) else ("PASS" if v else "FAIL"))), nd=4) if len(G) else "none computed")

# ----------------------------------------------------------------------------------------------- hypotheses
H = []  # rows for hypotheses.csv

def gain_block(df, arch, fault, attacks, metric="P_F1"):
    stdm = [m for m, a in ARCH.items() if a == arch and HARD[m] == 0][0]
    hrdm = [m for m, a in ARCH.items() if a == arch and HARD[m] == 1][0]
    d = dm(df, fault=fault); d = d[d.attack.isin(attacks)]
    x, y = d[d.model == hrdm][metric].to_numpy(), d[d.model == stdm][metric].to_numpy()
    return x, y, hrdm, stdm

ALL_ATT = ["none", "fgsm", "pgd", "cw"]; ADV = ["fgsm", "pgd", "cw"]
say("\n## H1: hardening gain persists under correlated replica failure\n")
say("Gain = mean over attack levels of [P(F1) of the PGD-AT model minus its undefended counterpart], i.e. estimated WITHIN each "
    "attack level and then averaged (an unblocked Welch test on 12 vs 12 pooled runs is dominated by the between-attack spread "
    "and has almost no power: this is a change to Section IV-E, which says Welch). CI: bootstrap within (model, attack) cells; "
    "p: Welch-Satterthwaite t-test of that stratified contrast (robust to unequal cell variances); Holm over the two primary tests (pod-kill, DNN and "
    "transformer). Primary pools all four attack levels; the adversarial-only pool (FGSM, PGD, C&W) is the sensitivity row.\n")
rows = []
for pool_name, pool in (("all 4 attack levels", ALL_ATT), ("adversarial only", ADV)):
    for arch in ("DNN", "TF"):
        for fault in ("none", "podkill_all"):
            x, y, hm, sm = gain_block(D, arch, fault, pool)
            if len(x) == 0 or len(y) == 0: continue
            d_ = dm(D, fault=fault); d_ = d_[d_.attack.isin(pool)]
            r = blocked_gain(d_[d_.model == hm], d_[d_.model == sm], "P_F1")
            rows.append(dict(pool=pool_name, arch=arch, fault=fault, contrast=f"{hm} - {sm}", n=r["n"], gain=r["gain"],
                             ci_lo=r["ci_lo"], ci_hi=r["ci_hi"], p=r["p"], holm_p=np.nan))
R1 = pd.DataFrame(rows)
if len(R1):
    for pool_name in R1["pool"].unique():
        m_ = (R1["pool"] == pool_name) & (R1.fault == "podkill_all")
        if m_.sum(): R1.loc[m_, "holm_p"] = holm(R1.loc[m_, "p"].fillna(1.0).to_numpy())
    say(md_table(R1))
    pr = R1[(R1["pool"] == "all 4 attack levels") & (R1.fault == "podkill_all")]
    h1_ok = len(pr) == 2 and bool(((pr.gain > 0) & (pr.ci_lo > 0) & (pr.holm_p < 0.05)).all())
    verdict = "criterion met" if h1_ok else ("criterion NOT met" if len(pr) == 2 else "cannot be evaluated yet (needs M1-M4 with pod-kill runs)")
    say(f"\nMechanical verdict (gain > 0, CI excludes 0 and Holm p < .05 for both architectures under pod-kill): **{verdict}**.")
    H.append(dict(hypothesis="H1", verdict=verdict))
    did = []
    for arch in ("DNN", "TF"):
        stdm = [m for m, a in ARCH.items() if a == arch and HARD[m] == 0][0]; hrdm = [m for m, a in ARCH.items() if a == arch and HARD[m] == 1][0]
        blocks = sorted(set(D.attack))
        def cells(fault, model): return [dm(D, fault=fault, model=model, attack=b)["P_F1"].to_numpy(float) for b in blocks]
        cf = [cells("podkill_all", hrdm), cells("podkill_all", stdm), cells("none", hrdm), cells("none", stdm)]
        if any(len(c) == 0 for grp in cf for c in grp): continue
        def est(g): return (np.mean([c.mean() for c in g[0]]) - np.mean([c.mean() for c in g[1]])) - (np.mean([c.mean() for c in g[2]]) - np.mean([c.mean() for c in g[3]]))
        draws = np.array([est([[c[RNG.integers(0, len(c), len(c))] for c in grp] for grp in cf]) for _ in range(args.boot)])
        g_none = float(np.mean([c.mean() for c in cf[2]]) - np.mean([c.mean() for c in cf[3]]))
        a_f = dm(D, fault="podkill_all", arch=arch).availability.mean(); a_n = dm(D, fault="none", arch=arch).availability.mean()
        did.append(dict(arch=arch, gain_pod_kill_minus_gain_none=float(est(cf)), ci_lo=float(np.quantile(draws, .025)), ci_hi=float(np.quantile(draws, .975)),
                        approx_shrinkage_from_lost_availability=float(g_none * (a_f / a_n - 1.0))))
    if did:
        say("\nDoes the fault change the gain? (gain under pod-kill minus gain without fault, bootstrap 95% CI). Because P = A x F, a fault that only removes requests shrinks the gain by about gain_none x (A_fault/A_none - 1); that approximate value is in the last column.\n")
        say(md_table(pd.DataFrame(did)))
else:
    say("not computable yet (needs a hardened and a standard model of the same architecture)")
    H.append(dict(hypothesis="H1", verdict="cannot be evaluated yet"))

say("\n## H2: independence of fault and attack effects\n")
say("Two-way ANOVA interaction per model: fault x attack on run-level weighted F1 (and on attack-class recall as the sensitivity "
    "analysis). Across models: attack x model on availability within the pod-kill condition. Holm over all interaction tests "
    "in the first table. Partial eta-squared is the effect size. With 3 replicates per cell, a non-significant interaction is weak "
    "evidence of absence; read eta-squared, not p alone.\n")
rows = []
for m in sorted(D.model.unique()):
    d = D[D.model == m]
    if d.fault.nunique() < 2: continue
    for metric in ("wF1", "attack_recall"):
        r = two_way(d, metric, "fault", "attack")
        mad = max(abs(dm(d, fault="podkill_all", attack=a_)[metric].mean() - dm(d, fault="none", attack=a_)[metric].mean()) for a_ in sorted(d.attack.unique()))
        rows.append(dict(test=f"{m}: fault x attack", outcome=metric, max_abs_diff=float(mad), **r))
d = dm(D, fault="podkill_all")
if d.model.nunique() > 1:
    r = two_way(d, "availability", "model", "attack")
    mad = max(d[d.attack == a_].groupby("model").availability.mean().agg(lambda v: v.max() - v.min()) for a_ in sorted(d.attack.unique()))
    rows.append(dict(test="pod-kill runs: model x attack", outcome="availability", max_abs_diff=float(mad), **r))
R2 = pd.DataFrame(rows)
if len(R2):
    prim = R2.outcome.isin(["wF1", "availability"])
    R2["holm_p"] = np.nan; R2.loc[prim, "holm_p"] = holm(R2.loc[prim, "p"].fillna(1.0).to_numpy())
    say(md_table(R2))
    sig = prim & (R2["holm_p"] < 0.05)
    rel = sig & (R2["max_abs_diff"] >= args.delta_f1)
    if rel.any(): v2 = "interaction detected and practically relevant (see max_abs_diff)"
    elif sig.any(): v2 = "interaction statistically detectable but negligible in size (max_abs_diff below delta_f1)"
    else: v2 = "no interaction detected at Holm 5% (absence not proven)"
    say(f"\nMechanical verdict: **{v2}** (max_abs_diff = largest cell-mean difference in the outcome's own units; practical-relevance "
        f"threshold delta_f1 = {args.delta_f1} is an analyst-assistant placeholder).")
    H.append(dict(hypothesis="H2", verdict=v2))
else:
    say("not computable yet (needs both fault conditions).")
    H.append(dict(hypothesis="H2", verdict="cannot be evaluated yet"))

say("\n## H3: architecture\n")
say("(a) Does the hardening gain differ between architectures? Difference of gains (transformer minus DNN), each gain stratified "
    "by attack level as in H1, per fault condition: bootstrap 95% CI and a Welch-Satterthwaite t-test of the contrast; Holm over the two "
    "fault conditions.\n")
rows = []
for fault in ("none", "podkill_all"):
    d = dm(D, fault=fault)
    if d.arch.nunique() < 2 or d.hardened.nunique() < 2: continue
    blocks = sorted(set(D.attack))
    def cells(model): return [dm(D, fault=fault, model=model, attack=b)["P_F1"].to_numpy(float) for b in blocks]
    grp = [cells("M4"), cells("M3"), cells("M2"), cells("M1")]
    if any(len(c) == 0 for g_ in grp for c in g_): continue
    def est(g): return (np.mean([c.mean() for c in g[0]]) - np.mean([c.mean() for c in g[1]])) - (np.mean([c.mean() for c in g[2]]) - np.mean([c.mean() for c in g[3]]))
    draws = np.array([est([[c[RNG.integers(0, len(c), len(c))] for c in g_] for g_ in grp]) for _ in range(args.boot)])
    gd, lo, hi = float(est(grp)), float(np.quantile(draws, .025)), float(np.quantile(draws, .975))
    B_ = len(blocks)
    _, cdf, cp = contrast_test([c for g_ in grp for c in g_], [1.0 / B_] * B_ + [-1.0 / B_] * B_ + [-1.0 / B_] * B_ + [1.0 / B_] * B_)
    rows.append(dict(fault=fault, gain_TF_minus_gain_DNN=float(gd), ci_lo=lo, ci_hi=hi, welch_df=cdf, p=cp, p_holm_over_faults=np.nan))
R3a = pd.DataFrame(rows)
if len(R3a): R3a["p_holm_over_faults"] = holm(R3a["p"].fillna(1.0).to_numpy())
say(md_table(R3a) if len(R3a) else "not computable yet.")
say("\n(b) Does the availability response to the fault differ between architectures? Pod-kill runs, run-level availability and "
    "outage duration, DNN (M1, M2) vs transformer (M3, M4). The adjusted model regresses on architecture and log median latency "
    "(per-request cost proxy). Architecture and latency are strongly collinear by construction (two architectures, one cost "
    "level each), so the adjusted coefficient is weakly identified and should be read with its VIF.\n")
rows = []
d = dm(D, fault="podkill_all")
if d.arch.nunique() == 2:
    for metric in ("availability", "outage_s"):
        x, y = d[d.arch == "TF"][metric].to_numpy(), d[d.arch == "DNN"][metric].to_numpy()
        x, y = x[np.isfinite(x)], y[np.isfinite(y)]
        t, p = welch(x, y); lo, hi = boot(lambda a, b: a - b, [x, y])
        dd = d[np.isfinite(d[metric]) & d.lat_median_ms.notna()]
        X = np.column_stack([np.ones(len(dd)), (dd.arch == "TF").astype(float), np.log(dd.lat_median_ms)])
        beta, *_ = np.linalg.lstsq(X, dd[metric].to_numpy(float), rcond=None)
        resid = dd[metric].to_numpy(float) - X @ beta; dof = len(dd) - 3
        cov = (resid @ resid / dof) * np.linalg.inv(X.T @ X) if dof > 0 else np.full((3, 3), np.nan)
        se = math.sqrt(cov[1, 1]) if dof > 0 else np.nan
        padj = float(2 * stats.t.sf(abs(beta[1] / se), dof)) if dof > 0 and se > 0 else np.nan
        r2 = np.corrcoef(X[:, 1], X[:, 2])[0, 1] ** 2
        vif = float(1 / (1 - r2)) if r2 < 1 else np.inf
        ident = vif <= 10
        rows.append(dict(outcome=metric, TF_minus_DNN=float(x.mean() - y.mean()), ci_lo=lo, ci_hi=hi, welch_p=p,
                         adjusted_arch_coef=float(beta[1]) if ident else np.nan, adjusted_p=padj if ident else np.nan, VIF=vif,
                         note="" if ident else "NOT IDENTIFIABLE: architecture and cost are collinear (VIF > 10); adjusted estimate suppressed"))
R3b = pd.DataFrame(rows)
say(md_table(R3b) if len(R3b) else "not computable yet (needs a DNN and a transformer with pod-kill runs).")
H.append(dict(hypothesis="H3", verdict="see tables: (a) interaction/CI for gain difference, (b) availability/outage by architecture; judge, no mechanical rule"))

say("\n## H4: hardening is free at serving time\n")
say(f"Hardened minus standard, same architecture. Equivalence is declared if the 90% bootstrap CI lies within +-delta "
    f"(delta_ms = {args.delta_ms} ms for latency, delta_outage_s = {args.delta_outage_s} s for outage; both are analyst-assistant "
    f"placeholders). Latency uses no-fault runs only; outage and availability use pod-kill runs. Autoscaling behaviour is NOT "
    f"measured (replica counts are not logged), so that part of H4 cannot be tested with this grid.\n")
rows = []
for arch in ("DNN", "TF"):
    stdm = [m for m, a in ARCH.items() if a == arch and HARD[m] == 0][0]; hrdm = [m for m, a in ARCH.items() if a == arch and HARD[m] == 1][0]
    for metric, fault, delta in (("lat_median_ms", "none", args.delta_ms), ("outage_s", "podkill_all", args.delta_outage_s), ("availability", "podkill_all", 0.01)):
        x = dm(D, model=hrdm, fault=fault)[metric].to_numpy(float); y = dm(D, model=stdm, fault=fault)[metric].to_numpy(float)
        x, y = x[np.isfinite(x)], y[np.isfinite(y)]
        if len(x) == 0 or len(y) == 0: continue
        lo90, hi90 = boot(lambda a, b: a - b, [x, y], level=0.90)
        t, p = welch(x, y)
        rows.append(dict(arch=arch, outcome=metric, condition=fault, diff=float(x.mean() - y.mean()), ci90_lo=lo90, ci90_hi=hi90,
                         margin=delta, equivalent=bool(lo90 > -delta and hi90 < delta), welch_p=p))
R4 = pd.DataFrame(rows)
say(md_table(R4) if len(R4) else "not computable yet.")
if len(R4):
    ok4 = bool(R4.equivalent.all()); v4 = "equivalence established on every row" if ok4 else "equivalence NOT established on at least one row (this is lack of evidence for equality, not evidence of a difference)"
    say(f"\nMechanical verdict: **{v4}** (availability margin 0.01 is also a placeholder).")
    H.append(dict(hypothesis="H4", verdict=v4))
else:
    H.append(dict(hypothesis="H4", verdict="cannot be evaluated yet"))

# ----------------------------------------------------------------------------------------------- tables for the paper
say("\n## Table IV candidate: primary outcomes by model and fault (mean over attack levels and replicates)\n")
T4 = D.groupby(["model", "fault"]).agg(runs=("rep", "count"), availability=("availability", "mean"),
                                       outage_s=("outage_s", "mean"), P_F1=("P_F1", "mean"), P_recall=("P_recall", "mean"),
                                       latency_median_ms=("lat_median_ms", "mean")).reset_index()
say(md_table(T4)); T4.to_csv(os.path.join(args.out, "table_primary_outcomes.csv"), index=False)
say("\n## Offline-vs-served view: run-level weighted F1 by model and attack (no-fault runs)\n")
T5 = dm(D, fault="none").groupby(["model", "attack"]).agg(wF1=("wF1", "mean"), attack_recall=("attack_recall", "mean"),
                                                         accuracy=("accuracy_answered", "mean")).reset_index()
say(md_table(T5))

pd.DataFrame(H).to_csv(os.path.join(args.out, "hypotheses.csv"), index=False)
for name, df in (("h1_gain", R1), ("h2_interactions", R2), ("h3a_gain_difference", R3a), ("h3b_availability_by_arch", R3b), ("h4_equivalence", R4)):
    if len(df): df.to_csv(os.path.join(args.out, f"{name}.csv"), index=False)
with open(os.path.join(args.out, "analysis_report.md"), "w", encoding="utf-8") as f: f.write("\n".join(REPORT))
print("\n".join(REPORT))
print(f"\nWrote results to {args.out}/")
