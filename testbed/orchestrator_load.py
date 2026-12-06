"""
Load-arm orchestrator for the hardened-model study (extends orchestrator_hids.py).

Grid: 4 models x 2 faults (none, podkill_all) x 2 load levels (60 and 120 req/s) x PGD traffic only x 3 replicates
      = 48 runs of 420 s. The attack is fixed to PGD because attacks change detection quality, not cost.
Order: replicate blocks (outer loop); inside a block the model order is shuffled and, inside a model, the
       fault x load cells are shuffled (seeded). Model and time are therefore NOT confounded, unlike the 96-run grid.
       The serving model is switched only when it changes (12 switches for 3 replicates).

Per run: delete + re-create the HPA, force exactly 2 ready ids-service replicas, idle 20 s, start ONE open-loop load pod
at the target rate, sample replica count / HPA state / pod CPU every ~5 s into <run_id>.timeline.jsonl, warm up, apply the
fault, wait out the window, remove the fault, copy the (gzip-compressed, verified) request log out.
Finished runs are skipped on restart, so the script can be re-run to resume.

Usage:
  python orchestrator_load.py                       # full load grid
  python orchestrator_load.py --models M3 --faults podkill_all --loads 120 --reps 1 --window 120 --warmup 20 --results results_loadsmoke
  python orchestrator_load.py --dry-run
Requires: the hids-load:v1 image loaded in kind, k8s-load.yaml, k8s-hpa.yaml, k8s-manifests.yaml (applied), Chaos Mesh.
"""
import argparse, gzip, json, os, random, subprocess, sys, threading, time
from datetime import datetime, timezone

ALL_FAULTS = {"none": None, "podkill_all": "chaos-experiments/fault-podkill-all.yaml"}
PGD_FILE = "adv_pgd_eps0.05_{m}.jsonl"

ap = argparse.ArgumentParser()
ap.add_argument("--models", nargs="+", default=["M1", "M2", "M3", "M4"])
ap.add_argument("--faults", nargs="+", default=list(ALL_FAULTS), choices=list(ALL_FAULTS))
ap.add_argument("--loads", nargs="+", type=float, default=[60, 120], help="target request rate in req/s")
ap.add_argument("--reps", type=int, default=3)
ap.add_argument("--window", type=int, default=420)
ap.add_argument("--warmup", type=int, default=30)
ap.add_argument("--idle", type=int, default=20, help="seconds of idle time after the replica reset, before load starts")
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--results", default="results_load")
ap.add_argument("--dry-run", action="store_true")
args = ap.parse_args()

os.makedirs(args.results, exist_ok=True)
MANIFEST_PATH = os.path.join(args.results, "run_manifest.json")


def now():
    return datetime.now(timezone.utc).isoformat()


def kubectl(cmd, check=True):
    if args.dry_run:
        print("   [dry-run] kubectl", " ".join(cmd)); return subprocess.CompletedProcess(cmd, 0, "2", "")
    r = subprocess.run(["kubectl"] + cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        print(f"  [WARN] kubectl {' '.join(cmd)} failed:\n{r.stderr}")
    return r


def must(cmd):
    r = kubectl(cmd, check=False)
    if r.returncode != 0:
        sys.exit(f"[FATAL] kubectl {' '.join(cmd)} failed:\n{r.stderr}")
    return r


def sleep(sec):
    if args.dry_run: print(f"   [dry-run] sleep {sec}s")
    else: time.sleep(sec)


def load_manifest():
    if os.path.exists(MANIFEST_PATH): return json.load(open(MANIFEST_PATH))
    return {"completed": [], "runs": {}}


def save_manifest(m):
    json.dump(m, open(MANIFEST_PATH, "w"), indent=2)


def ids_status():
    r = kubectl(["get", "deploy", "ids-service", "-o", "jsonpath={.status.replicas},{.status.readyReplicas},{.status.updatedReplicas}"], check=False)
    try:
        a = (r.stdout or "").strip().split(",")
        return [int(x or 0) for x in a] + [0] * (3 - len(a))
    except ValueError:
        return [0, 0, 0]


def wait_ids_exactly(n, timeout=300):
    """wait until the deployment has exactly n pods, all ready and up to date, two polls in a row"""
    t0, good = time.time(), 0
    while args.dry_run or time.time() - t0 < timeout:
        total, ready, upd = ids_status()
        good = good + 1 if (total == n and ready == n and upd == n) else 0
        if good >= 2: return
        if args.dry_run: return
        time.sleep(3)
    sys.exit(f"[FATAL] ids-service did not settle at exactly {n} ready replicas within {timeout}s (status {ids_status()})")


def switch_model(model):
    path = f"/app/model/{model}.onnx"
    print(f"\n=== Switching ids-service to {model} ({path}) ===")
    must(["patch", "deployment/ids-service", "-p",
          '{"spec":{"strategy":{"type":"RollingUpdate","rollingUpdate":{"maxSurge":0,"maxUnavailable":1}}}}'])
    must(["set", "env", "deployment/ids-service", f"MODEL_PATH={path}"])
    must(["rollout", "status", "deployment/ids-service", "--timeout=300s"])
    r = kubectl(["get", "deploy", "ids-service", "-o", "jsonpath={.spec.template.spec.containers[0].env[?(@.name=='MODEL_PATH')].value}"], check=False)
    if not args.dry_run and r.stdout.strip() != path:
        sys.exit(f"[FATAL] MODEL_PATH is {r.stdout.strip()!r}, expected {path!r}")


def reset_cluster_state():
    """clean autoscaler history + exactly 2 ready replicas + idle period"""
    kubectl(["delete", "hpa", "ids-service-hpa", "--ignore-not-found=true"])
    must(["scale", "deployment/ids-service", "--replicas=2"])
    wait_ids_exactly(2)
    must(["apply", "-f", "k8s-hpa.yaml"])
    sleep(args.idle)


def set_load(traffic_file, rate, log_path):
    """exactly ONE load pod at a time (hostPath /logs is shared; see orchestrator_hids.set_replay)"""
    must(["scale", "deployment/hids-load", "--replicas=0"])
    kubectl(["wait", "--for=delete", "pod", "-l", "app=hids-load", "--timeout=90s"], check=False)
    if not args.dry_run:
        left = kubectl(["get", "pods", "-l", "app=hids-load", "-o", "name"], check=False).stdout.split()
        if left: sys.exit(f"[FATAL] old load pod(s) still present before restart: {left}")
    must(["set", "env", "deployment/hids-load", f"TRAFFIC_FILE=/app/{traffic_file}", f"TARGET_RPS={rate}", f"DETECTION_LOG_PATH={log_path}"])
    must(["scale", "deployment/hids-load", "--replicas=1"])
    must(["rollout", "status", "deployment/hids-load", "--timeout=120s"])


def load_pod():
    return kubectl(["get", "pods", "-l", "app=hids-load", "-o", "jsonpath={.items[0].metadata.name}"]).stdout.strip()


def cpu_m(tok):
    return float(tok[:-1]) if tok.endswith("m") else float(tok) * 1000.0


class Sampler(threading.Thread):
    """every ~5 s: deployment replicas / ready, HPA current / desired / utilisation; every 3rd sample also pod CPU (kubectl top)"""
    def __init__(self, path):
        super().__init__(daemon=True); self.path = path; self.stop_ev = threading.Event()

    def run(self):
        k = 0
        with open(self.path, "w") as f:
            while not self.stop_ev.is_set():
                t0 = time.time(); row = {"t": now()}
                try:
                    r = subprocess.run(["kubectl", "get", "deployment/ids-service", "horizontalpodautoscaler/ids-service-hpa", "-o", "json"],
                                       capture_output=True, text=True, timeout=20)
                    items = {i["kind"]: i for i in json.loads(r.stdout).get("items", [])}
                    d, h = items.get("Deployment", {}).get("status", {}), items.get("HorizontalPodAutoscaler", {}).get("status", {})
                    row.update(replicas=d.get("replicas"), ready=d.get("readyReplicas"), hpa_current=h.get("currentReplicas"),
                               hpa_desired=h.get("desiredReplicas"))
                    cm = h.get("currentMetrics") or []
                    row["hpa_util"] = cm[0].get("resource", {}).get("current", {}).get("averageUtilization") if cm else None
                    if k % 3 == 0:
                        top = subprocess.run(["kubectl", "top", "pod", "--no-headers"], capture_output=True, text=True, timeout=20).stdout
                        ids = [cpu_m(l.split()[1]) for l in top.splitlines() if l.startswith("ids-service") and len(l.split()) >= 3]
                        ld = [cpu_m(l.split()[1]) for l in top.splitlines() if l.startswith("hids-load") and len(l.split()) >= 3]
                        row["ids_pod_cpu_m"] = ids; row["load_pod_cpu_m"] = ld[0] if ld else None
                except Exception as e:
                    row["error"] = str(e)[:120]
                f.write(json.dumps(row) + "\n"); f.flush(); k += 1
                self.stop_ev.wait(max(0.5, 5.0 - (time.time() - t0)))


def collect_log(pod, remote, local_gz, tries=3):
    """freeze the first N complete lines, gzip them inside the pod, copy the static .gz, verify (parses, N lines, unique idx)"""
    snap = remote + ".snap.gz"
    for attempt in range(1, tries + 1):
        r = kubectl(["exec", pod, "--", "sh", "-c", f'n=$(wc -l < {remote}); head -n "$n" {remote} | gzip -c > {snap}; echo "$n"'], check=False)
        if args.dry_run:
            kubectl(["cp", f"default/{pod}:{snap}", local_gz]); return True
        try: n = int(r.stdout.strip().split()[-1])
        except Exception:
            print(f"  [WARN] snapshot failed (attempt {attempt}): {r.stderr.strip()[:200]}"); time.sleep(3); continue
        tmp = local_gz + ".tmp"
        if os.path.exists(tmp): os.remove(tmp)
        c = kubectl(["cp", f"default/{pod}:{snap}", tmp], check=False)
        try:
            with gzip.open(tmp, "rt", encoding="utf-8") as g:
                rows = [json.loads(l) for l in g if l.strip()]
            ok = c.returncode == 0 and len(rows) == n and n > 0 and len({x["idx"] for x in rows}) == n
        except Exception as e:
            ok = False; print(f"  [WARN] log verify error: {e}")
        if ok:
            os.replace(tmp, local_gz); print(f"  log verified: {n} records"); return True
        print(f"  [WARN] log copy failed verification (attempt {attempt}/{tries}); retrying"); time.sleep(3)
    return False


def main():
    man = load_manifest()
    plan = []
    for rep in range(args.reps):
        rng = random.Random(args.seed * 1000 + rep)
        models = list(args.models); rng.shuffle(models)
        for m in models:
            cells = [(f, L) for f in args.faults for L in args.loads]; rng.shuffle(cells)
            plan += [(m, rep, f, L) for f, L in cells]
    print(f"Planned runs: {len(plan)} | already complete: {len(man['completed'])} | window {args.window}s, warm-up {args.warmup}s")
    must(["apply", "-f", "k8s-load.yaml"])
    must(["scale", "deployment/traffic-replay", "--replicas=0"])         # the 2 req/s replay must not run during the load arm
    kubectl(["wait", "--for=delete", "pod", "-l", "app=traffic-replay", "--timeout=90s"], check=False)
    current_model = None
    for i, (model, rep, fault, rate) in enumerate(plan):
        run_id = f"{model}_{fault}_pgd_L{int(rate)}_rep{rep}"
        if run_id in man["completed"]: continue
        if model != current_model:
            switch_model(model); current_model = model
        print(f"\n[{i+1}/{len(plan)}] {run_id}  ({now()})")
        reset_cluster_state()
        tfile = PGD_FILE.format(m=model)
        remote, local = f"/logs/{run_id}.jsonl", os.path.join(args.results, f"{run_id}.jsonl.gz")
        tl_path = os.path.join(args.results, f"{run_id}.timeline.jsonl")
        t_start = now()
        set_load(tfile, rate, remote)
        t_ready = now()
        smp = None
        if not args.dry_run:
            smp = Sampler(tl_path); smp.start()
        print(f"  warm-up {args.warmup}s"); sleep(args.warmup)
        fy, t_fault = ALL_FAULTS[fault], None
        if fy:
            t_fault = now(); print(f"  applying fault {fault}"); kubectl(["apply", "-f", fy])
        sleep(args.window - args.warmup)
        t_end = now()
        if smp: smp.stop_ev.set(); smp.join(timeout=30)
        if fy: kubectl(["delete", "-f", fy, "--ignore-not-found=true"])
        pod = load_pod(); print(f"  collecting log from {pod}")
        ok = collect_log(pod, remote, local)
        must(["scale", "deployment/hids-load", "--replicas=0"])
        if not ok:
            print(f"  [WARN] could not collect a verified log for {run_id}; NOT marking complete (re-run to redo it)"); continue
        man["completed"].append(run_id)
        man["runs"][run_id] = {"model": model, "fault": fault, "attack": "pgd", "load_rps": rate, "replicate": rep, "traffic_file": tfile,
                                "t_start": t_start, "t_load_ready": t_ready, "t_fault_applied": t_fault, "t_end": t_end,
                                "window_s": args.window, "warmup_s": args.warmup, "timeline_file": f"{run_id}.timeline.jsonl"}
        if not args.dry_run: save_manifest(man)
        print(f"  complete ({len(man['completed'])} total)")
    must(["scale", "deployment/hids-load", "--replicas=0"])
    must(["scale", "deployment/traffic-replay", "--replicas=1"])
    done = all(f"{m}_{f}_pgd_L{int(L)}_rep{r}" in man["completed"] for m, r, f, L in plan)
    print("\nAll planned runs complete." if done else "\nStopped early; re-run to resume.")


if __name__ == "__main__":
    main()
