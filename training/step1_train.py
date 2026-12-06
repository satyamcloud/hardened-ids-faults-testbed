"""Step 1: train M1-M4 on the A3IDPS CICIDS2017 pipeline output and run the offline worst-case evaluation.
Usage (Colab):  python step1_train.py --data <path>/cicids_v2_primary.npz \
                                      --out <out_dir> --models M1 M2 M3 M4 --seed 0"""
import argparse, json, os, time
import numpy as np, torch
from imblearn.over_sampling import SMOTE
import hids_core as H

MODELS = {"M1": ("dnn", None), "M2": ("dnn", "pgd"), "M3": ("transformer", None), "M4": ("transformer", "pgd")}
ap = argparse.ArgumentParser()
ap.add_argument("--data", required=True); ap.add_argument("--out", required=True)
ap.add_argument("--models", nargs="+", default=list(MODELS)); ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--eps_train", type=float, default=0.10, help="PGD-AT training budget (A3IDPS selected 0.10)")
ap.add_argument("--eps_eval", nargs="+", type=float, default=[0.05, 0.10])
ap.add_argument("--max_epochs", type=int, default=60); ap.add_argument("--batch", type=int, default=2048)
ap.add_argument("--train_frac", type=float, default=1.0, help="subsample the (SMOTEd) training pool; for smoke tests / slow GPUs")
ap.add_argument("--eval_n", type=int, default=0, help="evaluate on a stratified-random subset of N test rows (0 = full test set)")
ap.add_argument("--no_collapse_guard", action="store_true", help="smoke tests only: do not abort when a class has F1=0")
ap.add_argument("--val_n", type=int, default=0, help="early-stopping validation subset size (0 = full validation set)")
ap.add_argument("--ckpt_dir", default="")
ap.add_argument("--smote_target", type=int, default=50000)
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)
if a.ckpt_dir: os.makedirs(a.ckpt_dir, exist_ok=True)
dev = torch.device("cuda" if torch.cuda.is_available() else "cpu"); print("device:", dev)

d = np.load(a.data)
Xtr, Xva, Xte = [d[k].astype("float32") for k in ("Xtr", "Xva", "Xte")]
ytr, yva, yte = [d[k].astype("int64") for k in ("ytr", "yva", "yte")]
D = Xtr.shape[1]; print("D =", D, "| train/val/test:", Xtr.shape, Xva.shape, Xte.shape)
assert D == 78 and Xtr.min() >= 0 and Xtr.max() <= 1, "expected 78 features scaled to [0,1]"

counts = np.bincount(ytr)
strategy = {c: a.smote_target for c in range(len(counts)) if counts[c] < a.smote_target}
Xs, ys = (SMOTE(random_state=0, k_neighbors=5, sampling_strategy=strategy).fit_resample(Xtr, ytr) if strategy else (Xtr, ytr))
Xs, ys = np.clip(Xs, 0, 1).astype("float32"), ys.astype("int64")
if a.train_frac < 1:
    rs = np.random.RandomState(0)   # stratified, so no class disappears
    keep = np.concatenate([rs.choice(np.where(ys == c)[0], max(50, int(a.train_frac * (ys == c).sum())), replace=False) for c in np.unique(ys)])
    Xs, ys = Xs[keep], ys[keep]
print("post-SMOTE train class counts:", np.bincount(ys))
cw = H.class_weights(ys); print("class weights:", cw.tolist())

if a.eval_n and a.eval_n < len(yte):
    sel = np.random.RandomState(1).choice(len(yte), a.eval_n, replace=False); Xe, ye = Xte[sel], yte[sel]
else: Xe, ye = Xte, yte

for mid in a.models:
    if os.path.exists(f"{a.out}/{mid}_seed{a.seed}.json"): print(f"{mid} seed {a.seed}: already finished, skipping"); continue
    arch, at = MODELS[mid]; t0 = time.time()
    model = H.build(arch, D); print(f"\n=== {mid}: {arch} {'PGD-AT' if at else 'standard'} | params (incl. BN buffers) = {H.n_params(model)}")
    H.fit(model, Xs, ys, Xva, yva, dev, a.seed, cw, at_eps=a.eps_train if at else None, batch=a.batch,
          max_epochs=a.max_epochs, val_n=a.val_n, ckpt=(f"{a.ckpt_dir}/{mid}_seed{a.seed}_ckpt.pt" if a.ckpt_dir else None), log=print, tag=mid)
    train_s = time.time() - t0
    clean = H.clean_eval(model, Xe, ye, dev); print("clean:", {k: round(v, 4) for k, v in clean.items() if k != "per_class_f1"}, clean["per_class_f1"])
    if not a.no_collapse_guard: H.collapse_check(clean, mid)
    rob = H.robust_eval(model, Xe, ye, dev, a.eps_eval)
    for e, r in rob.items(): print(f"  eps={e}: worst={r['worst']:.4f} fgsm={r['fgsm']:.4f} pgd_ce={r['pgd_ce']:.4f} pgd_margin={r['pgd_margin']:.4f}")
    torch.save({"arch": arch, "at": at, "state_dict": model.state_dict(), "seed": a.seed}, f"{a.out}/{mid}_seed{a.seed}.pt")
    json.dump({"model": mid, "arch": arch, "pgd_at": bool(at), "eps_train": a.eps_train if at else None, "params": H.n_params(model),
               "train_seconds": round(train_s, 1), "seed": a.seed, "eval_rows": int(len(ye)), "clean": clean, "robust": rob},
              open(f"{a.out}/{mid}_seed{a.seed}.json", "w"), indent=1)
print("\nDONE ->", a.out)
