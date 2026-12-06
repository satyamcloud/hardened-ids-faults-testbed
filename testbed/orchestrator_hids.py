"""
Experiment orchestrator for the hardened-model study.

Grid: 4 models x 2 faults (none, podkill_all) x 4 attacks (none, fgsm, pgd, cw) x 3 replicates = 96 runs of 420 s.
Order: model-major (the serving model is switched once per model); inside a model, replicates are the OUTER loop so
that each replicate block spans all conditions (slow drift of the machine then does not line up with one condition).

Per run: point replay at the traffic file + a fresh log, wait for the replay pod, warm up, apply the fault (if any),
wait out the window, remove the fault, copy the log out, record timestamps in the manifest. A run is only marked
complete when its log is non-empty, and finished runs are skipped on restart, so the script can be re-run to resume.

Usage:
  python orchestrator_hids.py                                   # full grid
  python orchestrator_hids.py --models M1 --faults podkill_all --attacks pgd --reps 1 --window 120 --warmup 20 --results results_smoke
  python orchestrator_hids.py --dry-run                         # print the commands only
Requires: Python 3 (stdlib only), kubectl on PATH, the kind cluster with Chaos Mesh, k8s-manifests.yaml applied.
"""
import argparse, json, os, subprocess, sys, time
from datetime import datetime, timezone

ALL_FAULTS = {"none": None, "podkill_all": "chaos-experiments/fault-podkill-all.yaml"}
ALL_ATTACKS = {"none": "traffic_sample.jsonl", "fgsm": "adv_fgsm_eps0.05_{m}.jsonl", "pgd": "adv_pgd_eps0.05_{m}.jsonl", "cw": "adv_cw_{m}.jsonl"}

ap = argparse.ArgumentParser()
ap.add_argument("--models", nargs="+", default=["M1", "M2", "M3", "M4"])
ap.add_argument("--faults", nargs="+", default=list(ALL_FAULTS), choices=list(ALL_FAULTS))
ap.add_argument("--attacks", nargs="+", default=list(ALL_ATTACKS), choices=list(ALL_ATTACKS))
ap.add_argument("--reps", type=int, default=3)
ap.add_argument("--window", type=int, default=420, help="total seconds per run, including warm-up")
ap.add_argument("--warmup", type=int, default=30)
ap.add_argument("--results", default="results_hids")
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
    if os.path.exists(MANIFEST_PATH):
        return json.load(open(MANIFEST_PATH))
    return {"completed": [], "runs": {}}


def save_manifest(m):
    json.dump(m, open(MANIFEST_PATH, "w"), indent=2)


def wait_ids_ready(min_ready=2, timeout=240):
    t0 = time.time()
    while args.dry_run or time.time() - t0 < timeout:
        r = kubectl(["get", "deploy", "ids-service", "-o", "jsonpath={.status.readyReplicas}"], check=False)
        try: ready = int((r.stdout or "0").strip() or 0)
        except ValueError: ready = 0
        if ready >= min_ready: return
        time.sleep(3)
    sys.exit(f"[FATAL] ids-service did not reach {min_ready} ready replicas within {timeout}s")


def switch_model(model):
    path = f"/app/model/{model}.onnx"
    print(f"\n=== Switching ids-service to {model} ({path}) ===")
    must(["patch", "deployment/ids-service", "-p",
          '{"spec":{"strategy":{"type":"RollingUpdate","rollingUpdate":{"maxSurge":0,"maxUnavailable":1}}}}'])
    must(["set", "env", "deployment/ids-service", f"MODEL_PATH={path}"])
    must(["rollout", "status", "deployment/ids-service", "--timeout=300s"])
    wait_ids_ready()
    r = kubectl(["get", "deploy", "ids-service", "-o", "jsonpath={.spec.template.spec.containers[0].env[?(@.name=='MODEL_PATH')].value}"], check=False)
    if not args.dry_run and r.stdout.strip() != path:
        sys.exit(f"[FATAL] MODEL_PATH is {r.stdout.strip()!r}, expected {path!r}")
    sleep(10)    # let both new replicas finish loading before measuring


def set_replay(traffic_file, log_path):
    """Exactly ONE replay pod may ever exist: /logs is a node-wide hostPath, so two overlapping pods corrupt the log
    (and double the request load). Scale to 0, wait until the old pod is gone, change env, scale to 1."""
    must(["scale", "deployment/traffic-replay", "--replicas=0"])
    kubectl(["wait", "--for=delete", "pod", "-l", "app=traffic-replay", "--timeout=90s"], check=False)
    if not args.dry_run:
        left = kubectl(["get", "pods", "-l", "app=traffic-replay", "-o", "name"], check=False).stdout.split()
        if left:
            sys.exit(f"[FATAL] old replay pod(s) still present before restart: {left}")
    must(["set", "env", "deployment/traffic-replay", f"TRAFFIC_FILE=/app/{traffic_file}", f"DETECTION_LOG_PATH={log_path}"])
    must(["scale", "deployment/traffic-replay", "--replicas=1"])
    must(["rollout", "status", "deployment/traffic-replay", "--timeout=120s"])


def replay_pod():
    return kubectl(["get", "pods", "-l", "app=traffic-replay", "-o", "jsonpath={.items[0].metadata.name}"]).stdout.strip()


def collect_log(pod, remote, local, tries=3):
    """Copy a replay log that is still being written, safely.
    kubectl cp on a growing file can return garbled data, so: (1) freeze the first N complete lines into a snapshot
    inside the pod, (2) copy the static snapshot, (3) verify every line parses and idx runs 0..N-1; retry on mismatch."""
    snap = remote + ".snap"
    for attempt in range(1, tries + 1):
        r = kubectl(["exec", pod, "--", "sh", "-c",
                     f'n=$(wc -l < {remote}); head -n "$n" {remote} > {snap}; echo "$n"'], check=False)
        if args.dry_run:
            kubectl(["cp", f"default/{pod}:{snap}", local]); return True
        try:
            n = int(r.stdout.strip().split()[-1])
        except Exception:
            print(f"  [WARN] snapshot failed (attempt {attempt}): {r.stderr.strip()[:200]}"); time.sleep(3); continue
        tmp = local + ".tmp"
        if os.path.exists(tmp): os.remove(tmp)
        c = kubectl(["cp", f"default/{pod}:{snap}", tmp], check=False)
        try:
            rows = [json.loads(l) for l in open(tmp, encoding="utf-8") if l.strip()]
            ok = (c.returncode == 0 and len(rows) == n and n > 0 and [x["idx"] for x in rows] == list(range(n)))
        except Exception as e:
            ok = False; print(f"  [WARN] log verify error: {e}")
        if ok:
            os.replace(tmp, local); print(f"  log verified: {n} records"); return True
        print(f"  [WARN] log copy failed verification (attempt {attempt}/{tries}); retrying")
        time.sleep(3)
    return False


def main():
    man = load_manifest()
    plan = [(m, rep, f, a) for m in args.models for rep in range(args.reps) for f in args.faults for a in args.attacks]
    print(f"Planned runs: {len(plan)} | already complete: {len(man['completed'])} | window {args.window}s, warm-up {args.warmup}s")
    current_model, done_now = None, 0
    for i, (model, rep, fault, attack) in enumerate(plan):
        run_id = f"{model}_{fault}_{attack}_rep{rep}"
        if run_id in man["completed"]: continue
        if model != current_model:
            switch_model(model); current_model = model
        wait_ids_ready()
        print(f"\n[{i+1}/{len(plan)}] {run_id}  ({now()})")
        tfile = ALL_ATTACKS[attack].format(m=model)
        remote, local = f"/logs/{run_id}.jsonl", os.path.join(args.results, f"{run_id}.jsonl")
        t_start = now()
        set_replay(tfile, remote)
        t_replay_ready = now()
        print(f"  warm-up {args.warmup}s"); sleep(args.warmup)
        fy, t_fault = ALL_FAULTS[fault], None
        if fy:
            t_fault = now(); print(f"  applying fault {fault}"); kubectl(["apply", "-f", fy])
        sleep(args.window - args.warmup)
        t_end = now()
        if fy:
            kubectl(["delete", "-f", fy, "--ignore-not-found=true"])
        pod = replay_pod(); print(f"  collecting log from {pod}")
        if not collect_log(pod, remote, local):
            print(f"  [WARN] could not collect a verified log for {run_id}; NOT marking complete (re-run to redo it)"); continue
        man["completed"].append(run_id)
        man["runs"][run_id] = {"model": model, "fault": fault, "attack": attack, "replicate": rep, "traffic_file": tfile,
                                "t_replay_start": t_start, "t_replay_ready": t_replay_ready, "t_fault_applied": t_fault, "t_end": t_end,
                                "window_s": args.window, "warmup_s": args.warmup}
        if not args.dry_run: save_manifest(man)
        done_now += 1
        print(f"  complete ({len(man['completed'])} total)")
    print("\nAll planned runs complete." if all(f"{m}_{f}_{a}_rep{r}" in man["completed"] for m, r, f, a in plan) else "\nStopped early; re-run to resume.")


if __name__ == "__main__":
    main()
