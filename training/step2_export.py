"""Step 2a: export M1-M4 checkpoints to ONNX, check parity against PyTorch, and benchmark single-request CPU latency.
Usage: python step2_export.py --ckpt_dir <dir with M*_seed0.pt> --out <dir for .onnx> --data <npz>"""
import argparse, json, os, time
import numpy as np, torch, onnx, onnxruntime as ort
import hids_core as H

ap = argparse.ArgumentParser()
ap.add_argument("--ckpt_dir", required=True); ap.add_argument("--out", required=True); ap.add_argument("--data", required=True)
ap.add_argument("--models", nargs="+", default=["M1", "M2", "M3", "M4"]); ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--n_check", type=int, default=20000); ap.add_argument("--n_bench", type=int, default=300)
a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)

d = np.load(a.data); Xte, yte = d["Xte"].astype("float32"), d["yte"].astype("int64")
sel = np.random.RandomState(7).choice(len(yte), min(a.n_check, len(yte)), replace=False); Xc, yc = Xte[sel], yte[sel]
report = {}
for mid in a.models:
    ck = torch.load(f"{a.ckpt_dir}/{mid}_seed{a.seed}.pt", map_location="cpu", weights_only=False)
    model = H.build(ck["arch"], Xte.shape[1]); model.load_state_dict(ck["state_dict"]); model.eval()
    path = f"{a.out}/{mid}.onnx"
    dummy = torch.rand(4, Xte.shape[1])
    try:   # legacy TorchScript exporter keeps the graph small and avoids the transformer fast-path op
        torch.onnx.export(model, dummy, path, input_names=["x"], output_names=["logits"], dynamic_axes={"x": {0: "batch"}, "logits": {0: "batch"}},
                          opset_version=17, dynamo=False)
    except TypeError:
        torch.onnx.export(model, dummy, path, input_names=["x"], output_names=["logits"], dynamic_axes={"x": {0: "batch"}, "logits": {0: "batch"}}, opset_version=17)
    onnx.checker.check_model(onnx.load(path))
    so = ort.SessionOptions(); so.intra_op_num_threads = 1; so.inter_op_num_threads = 1
    sess = ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])
    with torch.no_grad(): lt = np.concatenate([model(torch.as_tensor(Xc[i:i+4096])).numpy() for i in range(0, len(Xc), 4096)])
    lo = np.concatenate([sess.run(None, {"x": Xc[i:i+4096]})[0] for i in range(0, len(Xc), 4096)])
    agree = float((lt.argmax(1) == lo.argmax(1)).mean())
    f1_t = H.clean_eval(model, Xc, yc, torch.device("cpu"))["weighted_f1"]
    from sklearn.metrics import f1_score
    f1_o = float(f1_score(yc, lo.argmax(1), average="weighted", zero_division=0))
    lat = []
    for i in range(a.n_bench):
        x1 = Xc[i:i+1]; t0 = time.perf_counter(); sess.run(None, {"x": x1}); lat.append((time.perf_counter() - t0) * 1000)
    lat = np.array(lat[20:])
    report[mid] = {"arch": ck["arch"], "pgd_at": bool(ck["at"]), "onnx_mb": round(os.path.getsize(path) / 1e6, 2), "max_abs_logit_diff": float(np.abs(lt - lo).max()),
                   "argmax_agreement": agree, "weighted_f1_torch": f1_t, "weighted_f1_onnx": f1_o,
                   "cpu_1thread_batch1_ms": {"median": round(float(np.median(lat)), 3), "p95": round(float(np.percentile(lat, 95)), 3)}}
    print(mid, json.dumps(report[mid]))
json.dump(report, open(f"{a.out}/export_report.json", "w"), indent=1)
print("DONE ->", a.out)
