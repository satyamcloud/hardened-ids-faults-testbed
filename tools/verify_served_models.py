"""Which checkpoint folder produced the models you SERVED?  Run where torch + onnxruntime are installed (Colab is fine).
  python verify_served_models.py --onnx_dir <folder with M1.onnx..M4.onnx> --candidates matched10=<dir> step1=<dir>
Each candidate dir holds M*_seed0.pt. The script feeds the same 2,000 random inputs in [0,1] to the served ONNX file and to each
candidate checkpoint and reports the largest logit difference. The producing folder gives ~1e-5 or less; a different folder gives >= 0.01."""
import argparse, numpy as np, torch, onnxruntime as ort
import hids_core as H
ap = argparse.ArgumentParser(); ap.add_argument("--onnx_dir", required=True); ap.add_argument("--candidates", nargs="+", required=True)
ap.add_argument("--models", nargs="+", default=["M1", "M2", "M3", "M4"]); a = ap.parse_args()
X = np.random.RandomState(0).rand(2000, 78).astype("float32")
for mid in a.models:
    sess = ort.InferenceSession(f"{a.onnx_dir}/{mid}.onnx", providers=["CPUExecutionProvider"]); lo = sess.run(None, {"x": X})[0]
    res = {}
    for c in a.candidates:
        name, path = c.split("=", 1)
        try:
            ck = torch.load(f"{path}/{mid}_seed0.pt", map_location="cpu", weights_only=False)
            m = H.build(ck["arch"], 78); m.load_state_dict(ck["state_dict"]); m.eval()
            with torch.no_grad(): lt = m(torch.as_tensor(X)).numpy()
            res[name] = float(np.abs(lt - lo).max())
        except Exception as e: res[name] = f"error: {type(e).__name__}"
    best = min((k for k, v in res.items() if isinstance(v, float)), key=lambda k: res[k], default=None)
    print(mid, {k: (f"{v:.2e}" if isinstance(v, float) else v) for k, v in res.items()}, "->", f"SERVED = {best}" if best and res[best] < 1e-3 else "NO MATCH (neither candidate produced this ONNX)")
