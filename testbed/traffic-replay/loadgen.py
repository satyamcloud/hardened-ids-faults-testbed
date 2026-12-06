"""
Open-loop load generator (asyncio) for the load arm. Sends requests at a fixed target rate regardless of how fast the
service answers, so overload shows up as latency, timeouts and errors and never as a silently reduced offered rate.
Thousands of requests can be in flight at once (one lightweight task each). A NEW connection is used for every request,
like the original replay: kube-proxy then balances per request and pods added by the autoscaler receive traffic at once.

Env: IDS_SERVICE_URL, TRAFFIC_FILE, DETECTION_LOG_PATH, TARGET_RPS (float), REQUEST_TIMEOUT_SEC (default 5, TOTAL per request)

Log: one JSON line per COMPLETED request, in completion order (idx values are not consecutive in file order):
  idx, timestamp (UTC, time the request was sent), true_label, http_status, predicted_label, confidence,
  latency_ms (send to answer or failure), sched_lag_ms (how late it was sent relative to its schedule: client-side
  saturation indicator), error
"""
import asyncio, json, os, time
from datetime import datetime, timezone
import aiohttp

URL = os.environ.get("IDS_SERVICE_URL", "http://ids-service:8000/predict")
TRAFFIC_FILE = os.environ.get("TRAFFIC_FILE", "/app/traffic_sample.jsonl")
LOG_PATH = os.environ.get("DETECTION_LOG_PATH", "/logs/load_log.jsonl")
RPS = float(os.environ.get("TARGET_RPS", "50"))
TIMEOUT = float(os.environ.get("REQUEST_TIMEOUT_SEC", "5"))

traffic = [json.loads(l) for l in open(TRAFFIC_FILE) if l.strip()]
log = open(LOG_PATH, "w")
inflight = set()
counters = {"sent": 0, "done": 0}


async def one(session, idx, sched):
    row = traffic[idx % len(traffic)]
    t_send = time.perf_counter()
    entry = {"idx": idx, "timestamp": datetime.now(timezone.utc).isoformat(), "true_label": row["true_label_name"],
             "sched_lag_ms": round((t_send - sched) * 1000, 3)}
    try:
        async with session.post(URL, json={"features": row["features"]}) as r:
            entry["http_status"] = r.status
            if r.status == 200:
                b = await r.json(); entry["predicted_label"] = b.get("predicted_label"); entry["confidence"] = b.get("confidence")
            else:
                await r.read(); entry["predicted_label"] = None; entry["error"] = f"HTTP {r.status}"
    except Exception as e:
        entry["http_status"] = None; entry["predicted_label"] = None; entry["error"] = (type(e).__name__ + ": " + str(e))[:200]
    entry["latency_ms"] = round((time.perf_counter() - t_send) * 1000, 3)
    log.write(json.dumps(entry) + "\n"); log.flush()
    counters["done"] += 1


async def main():
    print(f"Loaded {len(traffic)} samples from {TRAFFIC_FILE}. Target {RPS} req/s (asyncio, new connection per request), logging to {LOG_PATH}", flush=True)
    conn = aiohttp.TCPConnector(limit=0, force_close=True, ttl_dns_cache=30)
    async with aiohttp.ClientSession(connector=conn, timeout=aiohttp.ClientTimeout(total=TIMEOUT)) as session:
        t0 = time.perf_counter(); idx = 0
        while True:
            sched = t0 + idx / RPS
            delay = sched - time.perf_counter()
            if delay > 0: await asyncio.sleep(delay)
            else: await asyncio.sleep(0)           # behind schedule: yield, then send immediately (catch-up)
            t = asyncio.ensure_future(one(session, idx, sched)); inflight.add(t); t.add_done_callback(inflight.discard)
            idx += 1; counters["sent"] += 1


asyncio.run(main())
