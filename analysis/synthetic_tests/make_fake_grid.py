"""SYNTHETIC test data for analyze_hids.py. NOT results. Planted effects are in PLANT below."""
import json, os, sys, random
from datetime import datetime, timedelta, timezone
out = sys.argv[1]; flag = sys.argv[2] if len(sys.argv) > 2 else ""
CL = ["BENIGN", "Brute Force", "DoS/DDoS", "PortScan", "Other"]
ACC = {"none": dict(M1=.995, M2=.994, M3=.995, M4=.994), "fgsm": dict(M1=.30, M2=.70, M3=.35, M4=.75),
       "pgd": dict(M1=.04, M2=.60, M3=.05, M4=.65), "cw": dict(M1=.02, M2=.17, M3=.03, M4=.18)}
LAT = dict(M1=4.0, M2=4.0, M3=5.5, M4=5.5)
os.makedirs(out, exist_ok=True); rng = random.Random(int(os.environ.get("SEED","1"))); man = {"completed": [], "runs": {}}
base = datetime(2026, 12, 2, 5, 0, 0, tzinfo=timezone.utc)
for rep in range(3):
    for m in ("M1", "M2", "M3", "M4"):
        for fault in ("none", "podkill_all"):
            for atk in ("none", "fgsm", "pgd", "cw"):
                rid = f"{m}_{fault}_{atk}_rep{rep}"; t0 = base + timedelta(minutes=8 * len(man["completed"]))
                out_s = 31.5; out_e = out_s + rng.gauss(7, 1.5) if fault != "none" else -1
                rows = []
                for i in range(840):
                    e = i * 0.5 + rng.uniform(0, 0.02); t = t0 + timedelta(seconds=e)
                    true = rng.choice(CL); ent = {"idx": i, "timestamp": t.isoformat(), "true_label": true}
                    if out_s <= e < out_e:
                        ent.update(http_status=None, predicted_label=None, error="timeout", latency_ms=5000.0)
                    else:
                        p = ACC[atk][m]
                        if flag == "interaction" and fault != "none" and m in ("M2", "M4") and atk == "pgd": p -= 0.25
                        pred = true if rng.random() < p else rng.choice([c for c in CL if c != true])
                        ent.update(http_status=200, predicted_label=pred, confidence=0.9, latency_ms=round(max(LAT[m] + rng.gauss(0, .4), 1), 3))
                    rows.append(ent)
                open(os.path.join(out, rid + ".jsonl"), "w").write("\n".join(json.dumps(r) for r in rows) + "\n")
                man["completed"].append(rid); man["runs"][rid] = dict(model=m, fault=fault, attack=atk, replicate=rep, warmup_s=30, window_s=420)
json.dump(man, open(os.path.join(out, "run_manifest.json"), "w"))
