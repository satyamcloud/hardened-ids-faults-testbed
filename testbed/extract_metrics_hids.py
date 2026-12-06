"""
Per-run metrics for the hardened-model study. Reads results_hids/*.jsonl plus run_manifest.json and writes metrics_summary.csv.
Stdlib only (runs on Windows with plain Python).

Per run:  availability (all requests / first --fault-window s after the fault), outage_s (first failed request to the first
success after it), accuracy and weighted/macro F1 over ANSWERED requests, effective accuracy (correct / all requests, so an
unanswered request counts as a miss: the fail-open reading used in the paper), per-class recall, client latency median / p95.
Usage: python extract_metrics_hids.py [results_dir] [--fault-window 120]
"""
import csv, glob, json, os, re, sys
from datetime import datetime
from statistics import median

CLASSES = ["BENIGN", "Brute Force", "DoS/DDoS", "PortScan", "Other"]
argv = [a for a in sys.argv[1:]]
FW = 120.0
if "--fault-window" in argv:
    i = argv.index("--fault-window"); FW = float(argv[i + 1]); del argv[i:i + 2]
RES = argv[0] if argv else "results_hids"
man = json.load(open(os.path.join(RES, "run_manifest.json"))) if os.path.exists(os.path.join(RES, "run_manifest.json")) else {"runs": {}}


def ts(s): return datetime.fromisoformat(s)


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))] if v else ""


def f1_stats(rows):
    tp = {c: 0 for c in CLASSES}; fp = {c: 0 for c in CLASSES}; sup = {c: 0 for c in CLASSES}
    for r in rows:
        t, p = r["true_label"], r["predicted_label"]
        sup[t] += 1
        if p == t: tp[t] += 1
        elif p in fp: fp[p] += 1
    f1, rec = {}, {}
    for c in CLASSES:
        pr = tp[c] / (tp[c] + fp[c]) if tp[c] + fp[c] else 0.0
        rc = tp[c] / sup[c] if sup[c] else 0.0
        rec[c] = rc
        f1[c] = 2 * pr * rc / (pr + rc) if pr + rc else 0.0
    n = sum(sup.values())
    wf1 = sum(f1[c] * sup[c] for c in CLASSES) / n if n else 0.0
    present = [c for c in CLASSES if sup[c]]
    mf1 = sum(f1[c] for c in present) / len(present) if present else 0.0
    return wf1, mf1, rec


out = []
for fp_ in sorted(glob.glob(os.path.join(RES, "*.jsonl"))):
    run_id = os.path.basename(fp_)[:-6]
    m = re.match(r"^(M\d)_(none|podkill_all)_(none|fgsm|pgd|cw)_rep(\d+)$", run_id)
    if not m: print("skip (name not recognised):", run_id); continue
    model, fault, attack, rep = m.group(1), m.group(2), m.group(3), int(m.group(4))
    rows = [json.loads(l) for l in open(fp_) if l.strip()]
    if not rows: print("empty log:", run_id); continue
    ok = [r for r in rows if r.get("http_status") == 200]
    bad = [r for r in rows if r.get("http_status") != 200]
    wf1, mf1, rec = f1_stats(ok) if ok else (0.0, 0.0, {c: 0.0 for c in CLASSES})
    correct = sum(1 for r in ok if r["predicted_label"] == r["true_label"])
    outage = ""
    if bad:
        first_bad = rows.index(bad[0]); rec_row = next((r for r in rows[first_bad:] if r.get("http_status") == 200), None)
        outage = round((ts(rec_row["timestamp"]) - ts(bad[0]["timestamp"])).total_seconds(), 2) if rec_row else "never_recovered"
    t_fault = man["runs"].get(run_id, {}).get("t_fault_applied")
    avail_fw = ""
    if t_fault:
        tf = ts(t_fault)
        win = [r for r in rows if 0 <= (ts(r["timestamp"]) - tf).total_seconds() <= FW]
        if win: avail_fw = round(sum(1 for r in win if r.get("http_status") == 200) / len(win), 4)
    lat = [r["latency_ms"] for r in ok if "latency_ms" in r]
    out.append({"model": model, "fault": fault, "attack": attack, "replicate": rep, "total_requests": len(rows), "answered": len(ok),
                "availability": round(len(ok) / len(rows), 4), f"availability_first_{int(FW)}s_after_fault": avail_fw, "outage_s": outage,
                "accuracy": round(correct / len(ok), 4) if ok else 0.0, "effective_accuracy": round(correct / len(rows), 4),
                "weighted_f1": round(wf1, 4), "macro_f1": round(mf1, 4),
                **{f"recall_{c}": round(rec[c], 4) for c in CLASSES},
                "latency_median_ms": round(median(lat), 3) if lat else "", "latency_p95_ms": round(pct(lat, 0.95), 3) if lat else ""})
if out:
    path = os.path.join(RES, "metrics_summary.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
    for r in out:
        print(f"{r['model']} {r['fault']:11s} {r['attack']:5s} rep{r['replicate']}: avail={r['availability']} outage={r['outage_s']} acc={r['accuracy']} effAcc={r['effective_accuracy']} wF1={r['weighted_f1']} lat={r['latency_median_ms']}ms")
    print(f"\nSaved {len(out)} runs -> {path}")
else:
    print("No result files found.")
