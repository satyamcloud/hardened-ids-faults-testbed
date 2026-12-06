"""Step 3: build the replay traffic files for the serving experiments.
One shared clean file + (FGSM, PGD, C&W) x (M1..M4) adversarial files, all in the testbed's JSONL format:
  {"true_label_name": str, "true_label": int, "features": [78 floats in [0,1]]}
Adversarial rows are white-box against each model's own PyTorch weights (eps = 0.05 for FGSM and PGD; C&W-L2 via ART with
the same hyper-parameters as the A3IDPS check). Run on Colab (GPU)."""
import argparse, json, os, time
import numpy as np, torch, torch.nn as nn
import hids_core as H

ap = argparse.ArgumentParser()
ap.add_argument("--data", required=True); ap.add_argument("--ckpt_dir", required=True); ap.add_argument("--out", required=True)
ap.add_argument("--onnx_dir", default="", help="if given, verify torch vs ONNX predictions on every written file")
ap.add_argument("--models", nargs="+", default=["M1", "M2", "M3", "M4"]); ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--per_class", type=int, default=200); ap.add_argument("--eps", type=float, default=0.05)
a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")

d = np.load(a.data); Xte, yte = d["Xte"].astype("float32"), d["yte"].astype("int64")
rs = np.random.RandomState(11); idx = []
for c in range(H.NCLS):
    pool = np.where(yte == c)[0]
    assert len(pool) >= a.per_class, f"class {H.CLASS_NAMES[c]} has only {len(pool)} test rows"
    idx.append(rs.choice(pool, a.per_class, replace=False))
idx = np.concatenate(idx); np.random.RandomState(12).shuffle(idx)      # shuffled ONCE so classes interleave in time
X, y = Xte[idx], yte[idx]
print("sample:", X.shape, "class counts:", np.bincount(y), "| index digest:", int(idx.sum()))
json.dump({"test_row_indices": idx.tolist()}, open(f"{a.out}/sample_indices.json", "w"))

def write(path, Xf, yf):
    with open(path, "w") as f:
        for xi, yi in zip(Xf, yf):
            f.write(json.dumps({"true_label_name": H.CLASS_NAMES[int(yi)], "true_label": int(yi), "features": [round(float(v), 7) for v in xi]}) + "\n")

def read(path):
    rows = [json.loads(l) for l in open(path) if l.strip()]
    return np.array([r["features"] for r in rows], dtype="float32"), np.array([r["true_label"] for r in rows])

write(f"{a.out}/traffic_sample.jsonl", X, y)
report = {"sample_class_counts": np.bincount(y).tolist(), "files": {}}
from art.estimators.classification import PyTorchClassifier
from art.attacks.evasion import CarliniL2Method
ort = None
if a.onnx_dir:
    import onnxruntime as ort

for mid in a.models:
    ck = torch.load(f"{a.ckpt_dir}/{mid}_seed{a.seed}.pt", map_location=dev, weights_only=False)
    model = H.build(ck["arch"], X.shape[1]).to(dev); model.load_state_dict(ck["state_dict"]); model.eval()
    t0 = time.time(); e = a.eps
    clean_acc = float((H.predict(model, X, dev) == y).mean())
    # FGSM
    Xf = H.run_attack(model, H.fgsm, X, y, dev, eps=e)
    # PGD: per-sample strongest of CE and margin (20 steps, 3 restarts)
    Xc = H.run_attack(model, H.pgd, X, y, dev, eps=e, steps=20, restarts=3, margin=False)
    Xm = H.run_attack(model, H.pgd, X, y, dev, eps=e, steps=20, restarts=3, margin=True)
    pc, pm = H.predict(model, Xc, dev), H.predict(model, Xm, dev)
    Xp = np.where((pc != y)[:, None], Xc, Xm)
    # Carlini-Wagner L2 through ART (same hyper-parameters as the A3IDPS cw_generalization_check)
    clf = PyTorchClassifier(model=model, loss=nn.CrossEntropyLoss(), input_shape=(X.shape[1],), nb_classes=H.NCLS, clip_values=(0.0, 1.0),
                            device_type="gpu" if dev.type == "cuda" else "cpu")
    atk = CarliniL2Method(classifier=clf, confidence=0.0, targeted=False, learning_rate=0.01, binary_search_steps=9, max_iter=100,
                          initial_const=0.01, max_halving=5, max_doubling=5, batch_size=100, verbose=False)
    Xw = np.clip(atk.generate(X), 0, 1).astype("float32")
    sess = ort.InferenceSession(f"{a.onnx_dir}/{mid}.onnx", providers=["CPUExecutionProvider"]) if ort else None
    for name, Xa in (("fgsm", Xf), ("pgd", Xp), ("cw", Xw)):
        fn = f"adv_{name}_eps{e}_{mid}.jsonl" if name != "cw" else f"adv_cw_{mid}.jsonl"
        write(f"{a.out}/{fn}", Xa, y); Xr, yr = read(f"{a.out}/{fn}")        # evaluate what is actually on disk
        p = H.predict(model, Xr, dev); dlt = Xr - X
        rec = {"model": mid, "attack": name, "acc_on_file": float((p == y).mean()), "clean_acc_on_sample": clean_acc,
               "linf_max": float(np.abs(dlt).max()), "l2_mean": float(np.linalg.norm(dlt, axis=1).mean()),
               "per_class_acc": {H.CLASS_NAMES[c]: float((p[y == c] == c).mean()) for c in range(H.NCLS)}}
        if sess is not None:
            po = np.concatenate([sess.run(None, {"x": Xr[i:i+512]})[0] for i in range(0, len(Xr), 512)]).argmax(1)
            rec["onnx_torch_agreement"] = float((po == p).mean())
        report["files"][fn] = rec
        print(f"{mid} {name:4s} acc_on_file={rec['acc_on_file']:.3f} (clean {clean_acc:.3f}) linf={rec['linf_max']:.3f} l2={rec['l2_mean']:.3f}"
              + (f" onnx_agree={rec['onnx_torch_agreement']:.4f}" if sess is not None else ""))
    print(f"[{mid}] done in {time.time()-t0:.0f}s")
json.dump(report, open(f"{a.out}/traffic_report.json", "w"), indent=1)
print("DONE ->", a.out, "| files:", len(report["files"]) + 1)
