"""
Load-arm analysis (PGD only; models x fault x load x reps). Run:
  python analyze_load.py <results_load_dir> --out <dir> [--margin_rel 0.10 --boot 10000]
Reads run_manifest.json, <run_id>.jsonl.gz (completion-order logs, idx not consecutive), <run_id>.timeline.jsonl.
Latency used everywhere = latency_ms + sched_lag_ms (queue-corrected; a late-sent request counts as late).
Fail-open: an unanswered request (timeout / error / non-200) is a miss. Window = [start, start+window_s) in SEND time.
Placeholders (NOT justified yet): --margin_rel 0.10 relative latency margin for 'hardening is free'.
With 3 replicates per cell, intervals are coarse; lead with effect sizes. Replicates replay identical traffic.
"""
import argparse, gzip, json, os, re, sys
from datetime import datetime
import numpy as np, pandas as pd
from sklearn.metrics import f1_score

ap = argparse.ArgumentParser()
ap.add_argument("results"); ap.add_argument("--out", default="analysis_load")
ap.add_argument("--margin_rel", type=float, default=0.10); ap.add_argument("--boot", type=int, default=10000)
ap.add_argument("--exclude", default="", help="comma-separated run_ids to drop (sensitivity / known-bad runs)")
ap.add_argument("--under_fault_s", type=float, default=20.0)
a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
rng = np.random.default_rng(0)
HARD = {"M1": 0, "M2": 1, "M3": 0, "M4": 1}; ARCH = {"M1": "DNN", "M2": "DNN", "M3": "TF", "M4": "TF"}
ts = lambda s: datetime.fromisoformat(s).timestamp()

def load_log(p):
    with gzip.open(p, "rt") as g: rows = [json.loads(l) for l in g if l.strip()]
    d = pd.DataFrame(rows); d["t"] = d["timestamp"].map(ts)
    d["ok"] = (d["http_status"] == 200); d["lat"] = d["latency_ms"] + d["sched_lag_ms"]
    return d.sort_values("t").reset_index(drop=True)

def macro_recall(ans):
    if not len(ans): return 0.0
    hit = (ans["predicted_label"] == ans["true_label"]).astype(float)
    return float(hit.groupby(ans["true_label"]).mean().mean())

def pct(x, q): return float(np.percentile(x, q)) if len(x) else np.nan

def state_stats(d):
    A = d["ok"].mean() if len(d) else np.nan
    ans = d[d["ok"]]
    F = f1_score(ans["true_label"], ans["predicted_label"], average="weighted", zero_division=0) if len(ans) else 0.0
    rec = macro_recall(ans)
    return dict(n=len(d), A=A, F=F, rec=rec, p50=pct(ans["lat"], 50), p95=pct(ans["lat"], 95), p99=pct(ans["lat"], 99))

def analyse_run(rid, m, base):
    d = load_log(os.path.join(a.results, rid + ".jsonl.gz"))
    W = m["window_s"]; warm = m["warmup_s"]
    t_ready_h = ts(m["t_load_ready"]); t_fault_h = ts(m["t_fault_applied"]) if m["t_fault_applied"] else t_ready_h + warm
    t0 = d["t"].iloc[0]                         # pod clock anchor (first send)
    tf = t0 + warm   # fault is scheduled warm s after generator start (+-2 s start-up error)
    d = d[(d["t"] >= t0) & (d["t"] < t0 + W)]
    tu = tf + a.under_fault_s
    S = {"H": d[d["t"] < tf], "U": d[(d["t"] >= tf) & (d["t"] < tu)], "R": d[d["t"] >= tu]}
    mu = {"H": warm, "U": a.under_fault_s, "R": W - warm - a.under_fault_s}; tot = sum(mu.values())
    st = {k: state_stats(v) for k, v in S.items()}
    P_F1 = sum(mu[k] / tot * st[k]["A"] * st[k]["F"] for k in S)
    P_rec = sum(mu[k] / tot * st[k]["A"] * st[k]["rec"] for k in S)
    allok = d[d["ok"]]
    # outage: first failure at/after tf -> first success after it (anchor-independent except for the search start)
    post = d[d["t"] >= tf]; fail = post[~post["ok"]]
    if len(fail):
        f0 = fail["t"].iloc[0]; s1 = post[(post["t"] > f0) & post["ok"]]
        outage = (s1["t"].iloc[0] - f0) if len(s1) else W - warm
        lastfail = fail["t"].iloc[-1] - tf
    else: outage, lastfail = 0.0, 0.0
    core = d[(d["t"] >= tf) & (d["t"] < tf + 30)]
    bins = np.floor(core["t"] - tf).astype(int); bav = core.groupby(bins)["ok"].mean()
    outage_bins = int((bav < 0.5).sum())                    # seconds in the 30 s after the fault with <50% of requests answered
    fail_core = int((~core["ok"]).sum()); fail_late = int((~d[d["t"] >= tf + 30]["ok"]).sum()); fail_pre = int((~d[d["t"] < tf]["ok"]).sum())
    row = dict(run_id=rid, model=m["model"], arch=ARCH[m["model"]], hardened=HARD[m["model"]], fault=m["fault"], load=int(m["load_rps"]),
               rep=m["replicate"], offered_rps=len(d) / W, avail=d["ok"].mean(), avail_H=st["H"]["A"], avail_U=st["U"]["A"], avail_R=st["R"]["A"],
               P_F1=P_F1, P_rec=P_rec, F1_H=st["H"]["F"], F1_R=st["R"]["F"], F1_all=f1_score(allok["true_label"], allok["predicted_label"], average="weighted", zero_division=0),
               rec_all=macro_recall(allok),
               p50_H=st["H"]["p50"], p95_H=st["H"]["p95"], p99_H=st["H"]["p99"], p95_U=st["U"]["p95"], p95_R=st["R"]["p95"], p99_R=st["R"]["p99"],
               p95_all=pct(allok["lat"], 95), p99_all=pct(allok["lat"], 99), outage_s=outage, last_fail_after_fault_s=lastfail, outage_bins_s=outage_bins, fail_core=fail_core, fail_late=fail_late, fail_pre=fail_pre,
               prefault_fail=1 - st["H"]["A"], max_sched_lag_p99=pct(d["sched_lag_ms"], 99), clock_gap_s=t0 - t_ready_h)
    # timeline
    tlp = os.path.join(a.results, m["timeline_file"])
    if os.path.exists(tlp):
        tl = pd.DataFrame([json.loads(l) for l in open(tlp) if l.strip()])
        if len(tl) and "replicas" in tl:
            tl["tt"] = tl["t"].map(ts) - t_ready_h; tl = tl[tl["tt"] <= W + 5]
            tl["replicas"] = pd.to_numeric(tl["replicas"], errors="coerce"); tl["ready"] = pd.to_numeric(tl["ready"], errors="coerce").fillna(0)
            dt = np.diff(tl["tt"].values, append=tl["tt"].values[-1] + 5)
            up = tl[tl["replicas"] > 2]
            row["start_replicas"] = float(tl["replicas"].iloc[0])
            row.update(max_replicas=tl["replicas"].max(), max_hpa_desired=pd.to_numeric(tl["hpa_desired"], errors="coerce").max(),
                       replica_seconds=float((tl["replicas"].fillna(2) * dt).sum()), mean_replicas=float(np.average(tl["replicas"].fillna(2), weights=dt)),
                       t_first_scaleup_s=float(up["tt"].iloc[0]) if len(up) else np.nan, max_hpa_util=pd.to_numeric(tl["hpa_util"], errors="coerce").max(),
                       min_ready_after_fault=float(tl[tl["tt"] >= warm]["ready"].min()) if len(tl[tl["tt"] >= warm]) else np.nan)
    return row

man = json.load(open(os.path.join(a.results, "run_manifest.json")))
rows = []
for rid in man["completed"]:
    try: rows.append(analyse_run(rid, man["runs"][rid], a.results))
    except Exception as e: print(f"[WARN] {rid}: {e}")
R = pd.DataFrame(rows)
ex = [x for x in a.exclude.split(",") if x]
if ex: R = R[~R["run_id"].isin(ex)].reset_index(drop=True); print("excluded runs:", ex)
dirty = R["start_replicas"] != 2 if "start_replicas" in R else pd.Series(False, index=R.index)
for c in ["max_replicas", "max_hpa_desired", "replica_seconds", "mean_replicas", "t_first_scaleup_s", "max_hpa_util", "min_ready_after_fault"]:
    if c in R: R.loc[dirty, c] = np.nan                    # replica metrics are only comparable when the run started from 2 replicas
R.to_csv(os.path.join(a.out, "run_metrics_load.csv"), index=False)
if R.empty: sys.exit("no runs")

# ---- gates / sanity
G = []
def gate(n, ok, msg): G.append((n, "PASS" if ok else "FAIL", msg))
exp = R.groupby(["model", "fault", "load"]).size()
gate("complete grid", (exp == exp.max()).all() and len(exp) == R[["model", "fault", "load"]].drop_duplicates().shape[0], f"{len(R)} runs, per-cell n = {exp.min()}..{exp.max()}")
r_ratio = (R["offered_rps"] / R["load"])
gate("offered rate ~ target", ((r_ratio > 0.97) & (r_ratio < 1.03)).all(), f"offered/target {r_ratio.min():.3f}..{r_ratio.max():.3f} (client keeping up)")
lagbad = R[R["max_sched_lag_p99"] >= 50]["run_id"].tolist()
gate("client not saturated", len(lagbad) == 0, f"p99 sched lag max {R['max_sched_lag_p99'].max():.1f} ms; {len(lagbad)} of {len(R)} runs >= 50 ms: {', '.join(lagbad) if lagbad else 'none'}")
gate("clock gap pod vs host", (R["clock_gap_s"].abs() < 15).all(), f"first send - t_load_ready = {R['clock_gap_s'].min():.1f}..{R['clock_gap_s'].max():.1f} s (large => WSL clock drift)")
nf = R[R["fault"] == "none"]
gate("clean autoscaler start (2 replicas at t=0)", not dirty.any(), f"{int(dirty.sum())} of {len(R)} runs started above 2 replicas; their replica metrics are set to NaN")
gate("no-fault runs available", len(nf) > 0, f"{len(nf)} runs")
ov = R[(R["fault"] == "none") & (R["prefault_fail"] > 0.01)]
gate("no overload at baseline (no fault)", ov.empty, "none" if ov.empty else "overloaded cells (>1% failures with no fault): " + ", ".join(sorted(set(ov['model'] + '@' + ov['load'].astype(str)))))
pd.DataFrame(G, columns=["gate", "status", "detail"]).to_csv(os.path.join(a.out, "gates_load.csv"), index=False)

# ---- cell summary
metrics = [c for c in ["avail", "P_F1", "P_rec", "F1_all", "rec_all", "p50_H", "p95_H", "p99_H", "p95_all", "p99_all", "outage_bins_s", "fail_core", "fail_late", "p95_R", "p99_R", "max_replicas", "replica_seconds", "t_first_scaleup_s", "max_hpa_util", "min_ready_after_fault"] if c in R]
C = R.groupby(["model", "fault", "load"])[metrics].agg(["mean", "std"]); C.columns = ["_".join(c) for c in C.columns]; C.to_csv(os.path.join(a.out, "cell_summary_load.csv"))

# ---- contrasts (difference of means with bootstrap over runs, n small => coarse)
def grp(df, **kw):
    for k, v in kw.items(): df = df[df[k] == v] if not isinstance(v, (list, tuple)) else df[df[k].isin(v)]
    return df
def diff(x, y, log=False):
    x, y = np.asarray(x, float), np.asarray(y, float)
    x, y = x[~np.isnan(x)], y[~np.isnan(y)]
    if len(x) < 2 or len(y) < 2: return np.nan, np.nan, np.nan
    if log: x, y = np.log(x), np.log(y)
    est = y.mean() - x.mean()
    bs = np.array([rng.choice(y, len(y)).mean() - rng.choice(x, len(x)).mean() for _ in range(a.boot)])
    lo, hi = np.percentile(bs, [2.5, 97.5])
    if log: est, lo, hi = np.exp(est), np.exp(lo), np.exp(hi)      # ratio
    return est, lo, hi
LOADS = sorted(int(x) for x in R["load"].unique()); LO, HI = LOADS[0], LOADS[-1]
CT = []
def add(name, scope, metric, x, y, log=False, note=""):
    e, lo, hi = diff(x, y, log); CT.append(dict(contrast=name, scope=scope, metric=metric, estimate=e, ci_lo=lo, ci_hi=hi, ratio=log, n_x=len(x), n_y=len(y), note=note))
for mdl in ["M1", "M2", "M3", "M4"]:                      # 1 load effect (high vs low)
    for f in ["none", "podkill_all"]:
        for met in ["avail", "P_F1", "p95_R", "outage_bins_s", "fail_late", "replica_seconds"]:
            if met in R: add(f"load effect ({HI} vs {LO})", f"{mdl}/{f}", met, grp(R, model=mdl, fault=f, load=LO)[met], grp(R, model=mdl, fault=f, load=HI)[met], log=met in ("p95_R", "replica_seconds"))
for arch, (s, h) in {"DNN": ("M1", "M2"), "TF": ("M3", "M4")}.items():        # 2 hardening cost, 5 gain persistence
    for f in ["none", "podkill_all"]:
        for L in LOADS:
            for met in ["p95_R", "replica_seconds", "outage_bins_s"]:
                if met in R: add("hardening cost (hard / std)", f"{arch}/{f}/L{L}", met, grp(R, model=s, fault=f, load=L)[met], grp(R, model=h, fault=f, load=L)[met], log=met != "outage_bins_s",
                                 note=f"equivalence margin +-{a.margin_rel:.0%} (placeholder)" if met != "outage_bins_s" else "")
            for met in ["F1_all", "rec_all", "P_F1"]:
                add("hardened-minus-standard gain", f"{arch}/{f}/L{L}", met, grp(R, model=s, fault=f, load=L)[met], grp(R, model=h, fault=f, load=L)[met])
for f in ["none", "podkill_all"]:                       # 3 architecture effect (TF minus DNN, both standard and both hardened pooled)
    for L in LOADS:
        for met in ["avail", "P_F1", "p95_R", "outage_bins_s", "fail_late", "max_replicas", "replica_seconds"]:
            if met in R: add("arch effect (TF vs DNN, models pooled)", f"{f}/L{L}", met, grp(R, arch="DNN", fault=f, load=L)[met], grp(R, arch="TF", fault=f, load=L)[met], log=met in ("p95_R", "replica_seconds"))
for f in ["none", "podkill_all"]:                       # 4 cost-matched comparison: TF at 100 vs DNN at 200 (same hardening status)
    for hd in [0, 1]:
        for met in ["avail", "P_F1", "p95_R", "outage_bins_s", "fail_late"]:
            add(f"cost-matched (TF@{LO} vs DNN@{HI})", f"{f}/{'hardened' if hd else 'standard'}", met, grp(R, arch="DNN", hardened=hd, fault=f, load=HI)[met], grp(R, arch="TF", hardened=hd, fault=f, load=LO)[met], log=met == "p95_R",
                note="service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration)")
T = pd.DataFrame(CT); T.to_csv(os.path.join(a.out, "contrasts_load.csv"), index=False)

# ---- report
def fmt(r):
    return f"{r.estimate:.3g} [{r.ci_lo:.3g}, {r.ci_hi:.3g}]" + (" x" if r.ratio else "")
L = ["# Load-arm analysis (PGD only)", "", f"Runs: {len(R)}; models {sorted(R.model.unique())}; loads {sorted(int(x) for x in R.load.unique())}; faults {sorted(R.fault.unique())}. n per cell {exp.min()}-{exp.max()}.",
     "Latency is queue-corrected (latency + sched_lag). Intervals are percentile bootstrap over runs; with 3 replicates replaying identical traffic they are coarse. Placeholders: equivalence margin ±%.0f%%." % (a.margin_rel * 100), "", "## Gates", ""]
L += [f"- **{n}**: {s} - {m}" for n, s, m in G]
L += ["", "## Cell means (selected)", "", C[[c for c in C.columns if c.endswith("_mean") and c.split('_mean')[0] in ('avail', 'P_F1', 'p95_all', 'outage_s', 'max_replicas', 'replica_seconds')]].round(3).to_markdown(), ""]
for name in T["contrast"].unique():
    L += [f"## {name}", "", "| scope | metric | estimate [95% CI] | note |", "|---|---|---|---|"]
    for _, r in T[T["contrast"] == name].iterrows(): L.append(f"| {r.scope} | {r.metric} | {fmt(r)} | {r.note} |")
    L.append("")
hc = T[(T["contrast"] == "hardening cost (hard / std)") & (T["metric"] == "p95_R")]
if len(hc):
    eq = hc.apply(lambda r: (r.ci_lo > 1 - a.margin_rel) and (r.ci_hi < 1 + a.margin_rel), axis=1)
    L += [f"## Hardening-cost equivalence on post-fault p95 latency (p95_R): {int(eq.sum())}/{len(eq)} cells have the 95% CI inside ±{a.margin_rel:.0%} (placeholder margin).", ""]
open(os.path.join(a.out, "analysis_report_load.md"), "w").write("\n".join(L)); print("\n".join(L[:30])); print("... full report:", os.path.join(a.out, "analysis_report_load.md"))
