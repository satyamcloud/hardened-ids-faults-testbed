import json
import time
import os
import requests
from datetime import datetime, timezone

IDS_SERVICE_URL = os.environ.get("IDS_SERVICE_URL", "http://ids-service:8000/predict")
TRAFFIC_FILE = os.environ.get("TRAFFIC_FILE", "/app/traffic_sample.jsonl")
REQUEST_INTERVAL_SEC = float(os.environ.get("REQUEST_INTERVAL_SEC", "0.5"))
LOG_PATH = os.environ.get("DETECTION_LOG_PATH", "/logs/detection_log.jsonl")
MAX_REQUESTS = int(os.environ.get("MAX_REQUESTS", "0"))     # 0 = run forever (used for local tests only)

os.makedirs(os.path.dirname(LOG_PATH) or ".", exist_ok=True)


def load_traffic():
    rows = []
    with open(TRAFFIC_FILE, "r") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def send_and_log(idx, row, log_file):
    entry = {"idx": idx, "timestamp": datetime.now(timezone.utc).isoformat(), "true_label": row["true_label_name"]}
    t0 = time.perf_counter()
    try:
        resp = requests.post(IDS_SERVICE_URL, json={"features": row["features"]}, timeout=5)
        entry["http_status"] = resp.status_code
        if resp.status_code == 200:
            body = resp.json()
            entry["predicted_label"] = body.get("predicted_label")
            entry["confidence"] = body.get("confidence")
        else:
            entry["predicted_label"] = None
            entry["error"] = f"HTTP {resp.status_code}"
    except requests.exceptions.RequestException as e:
        # a killed or unreachable pod shows up here as a failed request, not a wrong prediction
        entry["http_status"] = None
        entry["predicted_label"] = None
        entry["error"] = str(e)
    entry["latency_ms"] = round((time.perf_counter() - t0) * 1000, 3)   # client-observed, includes timeouts
    log_file.write(json.dumps(entry) + "\n")
    log_file.flush()
    return entry


def main():
    traffic = load_traffic()
    print(f"Loaded {len(traffic)} samples from {TRAFFIC_FILE}. One request every {REQUEST_INTERVAL_SEC}s, logging to {LOG_PATH}", flush=True)
    idx = 0
    with open(LOG_PATH, "w") as log_file:
        while True:
            row = traffic[idx % len(traffic)]
            result = send_and_log(idx, row, log_file)
            status = "OK" if result.get("http_status") == 200 else "FAIL"
            print(f"[{idx}] true={row['true_label_name']} pred={result.get('predicted_label')} status={status}", flush=True)
            idx += 1
            if MAX_REQUESTS and idx >= MAX_REQUESTS:
                break
            time.sleep(REQUEST_INTERVAL_SEC)


if __name__ == "__main__":
    main()
