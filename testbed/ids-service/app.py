import json
import os
import numpy as np
import onnxruntime as ort
from fastapi import FastAPI
from pydantic import BaseModel
from typing import List

# Which model this replica serves is chosen by an environment variable, so the orchestrator can switch
# models with `kubectl set env` without rebuilding the image.
MODEL_PATH = os.environ.get("MODEL_PATH", "/app/model/M1.onnx")
LABELS_PATH = os.environ.get("LABELS_PATH", "/app/model/labels.json")
ORT_THREADS = int(os.environ.get("ORT_THREADS", "1"))   # one thread: per-request cost is then independent of node core count

app = FastAPI(title="Cloud IDS Inference Service")

session = None
input_name = None
n_features = None
label_list = None


@app.on_event("startup")
def load_model():
    global session, input_name, n_features, label_list
    so = ort.SessionOptions()
    so.intra_op_num_threads = ORT_THREADS
    so.inter_op_num_threads = 1
    session = ort.InferenceSession(MODEL_PATH, so, providers=["CPUExecutionProvider"])
    input_meta = session.get_inputs()[0]
    input_name = input_meta.name
    n_features = input_meta.shape[1]
    with open(LABELS_PATH) as f:
        label_list = json.load(f)
    print(f"Model loaded: {MODEL_PATH}. Input features: {n_features}. Classes: {len(label_list)}. ORT threads: {ORT_THREADS}", flush=True)


class PredictRequest(BaseModel):
    features: List[float]


class PredictResponse(BaseModel):
    predicted_label: str
    predicted_index: int
    confidence: float


@app.get("/health")
def health():
    if session is None:
        return {"status": "not_ready"}
    return {"status": "ok", "model": os.path.basename(MODEL_PATH)}


@app.post("/predict", response_model=PredictResponse)
def predict(req: PredictRequest):
    x = np.array(req.features, dtype=np.float32).reshape(1, -1)
    if x.shape[1] != n_features:
        return PredictResponse(predicted_label="ERROR_FEATURE_MISMATCH", predicted_index=-1, confidence=0.0)
    logits = session.run(None, {input_name: x})[0][0]
    probs = np.exp(logits - np.max(logits))
    probs = probs / probs.sum()
    pred_idx = int(np.argmax(probs))
    return PredictResponse(predicted_label=str(label_list[pred_idx]), predicted_index=pred_idx, confidence=float(probs[pred_idx]))
