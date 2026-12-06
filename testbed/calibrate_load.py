"""
Load calibration: per-pod saturation and CPU cost per request for one model at a time.
HPA is removed and ids-service is held at ONE replica, so the numbers describe a single pod (500m CPU limit).
At the end the normal manifest is re-applied (HPA back, 2 replicas, replay at 2 req/s).

Usage: python calibrate_load.py --models M1 M3 [--rates 20 40 80 120 160 240 320] [--warmup 15] [--hold 45]
Output: calibration_results.csv (one row per model x rate)
"""
import argparse, csv, json, os, subprocess, sys, time
from statistics import median

ap = argparse.ArgumentParser()
ap.add_argument("--models", nargs="+", default=["M1", "M3"])
ap.add_argument("--rates", nargs="+", type=float, default=[20, 40, 80, 120, 160, 240, 320])
ap.add_argument("--warmup", type=int, default=15)
ap.add_argument("--hold", type=int, default=45)
ap.add_argument("--out", default="calibration_results.csv")
ap.add_argument("--dry-run", action="store_true")
args = ap.parse_args()


def kubectl(cmd, check=True):
    if args.dry_run:
        print("   [dry-run] kubectl", " ".join(cmd)); return subprocess.CompletedProcess(cmd, 0, "1", "")
    r = subprocess.run(["kubectl"] + cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        print(f"  [WARN] kubectl {' '.join(cmd)} failed:\n{r.stderr}")
    return r


def must(cmd):
    r = kubectl(cmd, check=False)
    if r.returncode != 0: sys.exit(f"[FATAL] kubectl {' '.join(cmd)} failed:\n{r.stderr}")
    return r


def sleep(s):
    if args.dry_run: print(f"   [dry-run] sleep {s}s")
    else: time.sleep(s)


def scale_load(n):
    must(["scale", "deployment/hids-load", f"--replicas={n}"])
    if n == 0:
        kubectl(["wait", "--for=delete", "pod", "-l", "app=hids-load", "--timeout=90s"], check=False)
        if not args.dry_run:
            left = kubectl(["get", "pods", "-l", "app=hids-load", "-o", "name"], check=False).stdout.split()
            if left: sys.exit(f"[FATAL] load pod(s) still present: {left}")


def cpu_m(tok):
    return float(tok[:-1]) if tok.endswith("m") else float(tok) * 1000.0


def top_sample():
    r = kubectl(["top", "pod", "--no-headers"], check=False)
    ids, load = [], None
    for line in r.stdout.splitlines():
        p = line.split()
        if len(p) < 3: continue
        if p[0].startswith("ids-service"): ids.append(cpu_m(p[1]))
        elif p[0].startswith("hids-load"): load = cpu_m(p[1])
    return (sum(ids) if ids else None), load


def collect(run_id, local):
    pod = kubectl(["get", "pods", "-l", "app=hids-load", "-o", "jsonpath={.items[0].metadata.name}"]).stdout.strip()
    remote = f"/logs/{run_id}.jsonl"; snap = remote + ".snap"
    for _ in range(3):
        r = kubectl(["exec", pod, "--", "sh", "-c", f'n=$(wc -l < {remote}); head -n "$n" {remote} > {snap}; echo "$n"'], check=False)
        if args.dry_run: return []
        try: n = int(r.stdout.strip().split()[-1])
        except Exception: time.sleep(3); continue
        kubectl(["cp", f"default/{pod}:{snap}", local], check=False)
        try:
            rows = [json.loads(l) for l in open(local, encoding="utf-8") if l.strip()]
            if len(rows) == n and n > 0 and len({x["idx"] for x in rows}) == n: return rows
        except Exception: pass
        time.sleep(3)
    sys.exit(f"[FATAL] could not collect a verified log for {run_id}")


def pct(v, q):
    v = sorted(v); return v[min(len(v) - 1, int(round(q * (len(v) - 1))))] if v else float("nan")


def main():
    os.makedirs("calibration_logs", exist_ok=True)
    must(["apply", "-f", "k8s-load.yaml"])
    kubectl(["delete", "hpa", "ids-service-hpa", "--ignore-not-found=true"])
    must(["scale", "deployment/traffic-replay", "--replicas=0"])
    must(["patch", "deployment/ids-service", "-p", '{"spec":{"strategy":{"type":"RollingUpdate","rollingUpdate":{"maxSurge":0,"maxUnavailable":1}}}}'])
    must(["scale", "deployment/ids-service", "--replicas=1"])
    scale_load(0)
    rows_out = []
    for model in args.models:
        must(["set", "env", "deployment/ids-service", f"MODEL_PATH=/app/model/{model}.onnx"])
        must(["rollout", "status", "deployment/ids-service", "--timeout=300s"])
        sleep(15)
        print(f"\n=== calibrating {model} (1 replica) ===")
        for rate in args.rates:
            run_id = f"cal_{model}_{int(rate)}"
            scale_load(0)
            must(["set", "env", "deployment/hids-load", "TRAFFIC_FILE=/app/traffic_sample.jsonl", f"TARGET_RPS={rate}",
                  f"DETECTION_LOG_PATH=/logs/{run_id}.jsonl"])
            scale_load(1)
            must(["rollout", "status", "deployment/hids-load", "--timeout=120s"])
            sleep(args.warmup)
            ids_s, load_s = [], []
            t_end = time.time() + args.hold
            while time.time() < t_end or args.dry_run:
                a, b = top_sample()
                if a is not None: ids_s.append(a)
                if b is not None: load_s.append(b)
                sleep(15)
                if args.dry_run: break
            rows = collect(run_id, os.path.join("calibration_logs", run_id + ".jsonl"))
            scale_load(0)
            if args.dry_run: continue
            rows.sort(key=lambda x: x["idx"])
            t0 = rows[0]["timestamp"]
            from datetime import datetime
            ts0 = datetime.fromisoformat(t0)
            win = [x for x in rows if (datetime.fromisoformat(x["timestamp"]) - ts0).total_seconds() >= args.warmup]
            if not win: print("  [WARN] empty window"); continue
            dur = (datetime.fromisoformat(win[-1]["timestamp"]) - datetime.fromisoformat(win[0]["timestamp"])).total_seconds() or 1.0
            ok = [x for x in win if x.get("http_status") == 200]
            lat = [x["latency_ms"] for x in ok]
            row = dict(model=model, target_rps=rate, sent_rps=round(len(win) / dur, 1), ok_rps=round(len(ok) / dur, 1),
                       error_pct=round(100 * (1 - len(ok) / len(win)), 2), p50_ms=round(pct(lat, .5), 2), p95_ms=round(pct(lat, .95), 2),
                       p99_ms=round(pct(lat, .99), 2), sched_lag_p95_ms=round(pct([x["sched_lag_ms"] for x in win], .95), 2),
                       ids_cpu_m=round(median(ids_s), 1) if ids_s else "", load_cpu_m=round(median(load_s), 1) if load_s else "")
            row["cpu_ms_per_req"] = round(row["ids_cpu_m"] / row["ok_rps"], 2) if ids_s and row["ok_rps"] else ""
            rows_out.append(row); print("  ", row)
            if row["error_pct"] > 20 or row["p95_ms"] > 2000:
                print(f"  {model} saturated at {rate} req/s; skipping higher rates"); break
    if rows_out:
        with open(args.out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows_out[0].keys())); w.writeheader(); w.writerows(rows_out)
        print(f"\nSaved {args.out}")
    print("\nRestoring the normal manifest (HPA, 2 replicas, replay at 2 req/s)")
    scale_load(0)
    must(["apply", "-f", "k8s-manifests.yaml"])
    must(["scale", "deployment/ids-service", "--replicas=2"])
    must(["scale", "deployment/traffic-replay", "--replicas=1"])
    print("done")


if __name__ == "__main__":
    main()
