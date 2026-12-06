"""Synthetic load-arm data (NOT real). Usage: python make_fake_load.py <outdir>"""
import json, gzip, sys, os, numpy as np
from datetime import datetime, timezone, timedelta
out = sys.argv[1]; os.makedirs(out, exist_ok=True); rng = np.random.default_rng(1)
W, warm = 120, 20; classes = ["Benign", "DoS", "PortScan", "BruteForce"]
man = {"completed": [], "runs": {}}; base = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)
k = 0
for rep in range(3):
  for mdl in ["M1", "M2", "M3", "M4"]:
    tf_ = mdl in ("M3", "M4"); hard = mdl in ("M2", "M4")
    for fault in ["none", "podkill_all"]:
      for L in [100, 200]:
        rid = f"{mdl}_{fault}_pgd_L{L}_rep{rep}"; t_ready = base + timedelta(seconds=k * 600); k += 1
        t0 = t_ready + timedelta(seconds=1.5)
        svc_ms = 4.0 * (2.0 if tf_ else 1.0) * (1.03 if hard else 1.0); cap = 160 if tf_ else 320    # per-replica capacity
        acc = (0.55 + 0.25 * hard - (0.04 if tf_ and hard else 0))
        rows = []; n = int(W * L); reps = 2; scaled = None
        for i in range(n):
            t = i / L; ts_ = t0 + timedelta(seconds=t); y = classes[i % 4]
            outage = fault == "podkill_all" and warm <= t < warm + rng.normal(6.5, 0.5)
            util = L / (cap * reps)
            if scaled is None and util > 0.6 and t > 15: scaled = t + 25
            if scaled and t > scaled: reps = min(6, max(reps, 3 if util > 0.6 else 2)); 
            ru = L / (cap * reps)
            lat = svc_ms * (1 + 3 * max(0, ru - 0.5) ** 2 * 6) * rng.lognormal(0, 0.25)
            lag = abs(rng.normal(0.4, 0.3))
            e = {"idx": i, "timestamp": ts_.isoformat(), "true_label": y, "sched_lag_ms": round(lag, 3)}
            if outage: e.update(http_status=None, predicted_label=None, error="ConnectorError", latency_ms=round(rng.uniform(2, 5000), 2))
            else:
                p = y if rng.random() < acc else classes[rng.integers(4)]
                e.update(http_status=200, predicted_label=p, confidence=0.9, latency_ms=round(lat, 3))
            rows.append(e)
        rng.shuffle(rows[:]); order = np.argsort([r["timestamp"] for r in rows]); rows = [rows[j] for j in order]
        for j in range(0, len(rows) - 5, 50): rows[j], rows[j + 3] = rows[j + 3], rows[j]          # completion order != idx order
        with gzip.open(os.path.join(out, rid + ".jsonl.gz"), "wt") as g:
            for r in rows: g.write(json.dumps(r) + "\n")
        with open(os.path.join(out, rid + ".timeline.jsonl"), "w") as f:
            for s in range(0, W + 5, 5):
                reps_s = 2 + (1 if (L / (cap * 2) > 0.6 and s > 40) else 0)
                ready = 0 if (fault == "podkill_all" and warm <= s < warm + 6) else reps_s
                f.write(json.dumps({"t": (t_ready + timedelta(seconds=s)).isoformat(), "replicas": reps_s, "ready": ready, "hpa_current": reps_s, "hpa_desired": reps_s, "hpa_util": int(100 * L / (cap * 2) * 0.6)}) + "\n")
        man["completed"].append(rid)
        man["runs"][rid] = {"model": mdl, "fault": fault, "attack": "pgd", "load_rps": float(L), "replicate": rep, "traffic_file": "x", "t_start": t_ready.isoformat(),
            "t_load_ready": t_ready.isoformat(), "t_fault_applied": (t_ready + timedelta(seconds=warm)).isoformat() if fault != "none" else None,
            "t_end": (t_ready + timedelta(seconds=W)).isoformat(), "window_s": W, "warmup_s": warm, "timeline_file": rid + ".timeline.jsonl"}
json.dump(man, open(os.path.join(out, "run_manifest.json"), "w"))
print("wrote", len(man["completed"]), "runs")
