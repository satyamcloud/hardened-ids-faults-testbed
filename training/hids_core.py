"""Core library for the 'Hardened but Not Dependable?' study (PyTorch).
Re-implements the A3IDPS CICIDS2017 pipeline (github.com/satyamcloud/a3idps, scripts/cicids2017/stage2_baselines.py
and stage4a_seeds.py) so that M1-M4 share one code path. Differences from the Keras original are listed in NOTES.md."""
import json, math, os, random, time
import numpy as np
import torch, torch.nn as nn, torch.nn.functional as F
from sklearn.metrics import accuracy_score, f1_score
from sklearn.utils.class_weight import compute_class_weight

CLASS_NAMES = ["BENIGN", "Brute Force", "DoS/DDoS", "PortScan", "Other"]
NCLS = 5

def set_seed(s):
    random.seed(s); np.random.seed(s); torch.manual_seed(s); torch.cuda.manual_seed_all(s)

# ---------------------------------------------------------------- models (output = logits)
class DNN(nn.Module):
    """78->256->128->64->5; BN on first hidden layer, dropout 0.3 on the others (62,725 params incl. BN buffers)."""
    def __init__(self, d=78, ncls=NCLS):
        super().__init__()
        self.l1, self.bn = nn.Linear(d, 256), nn.BatchNorm1d(256)
        self.l2, self.l3, self.out = nn.Linear(256, 128), nn.Linear(128, 64), nn.Linear(64, ncls)
        self.drop = nn.Dropout(0.3)
    def forward(self, x):
        x = F.relu(self.bn(self.l1(x)))
        x = F.relu(self.drop(self.l2(x)))
        x = F.relu(self.drop(self.l3(x)))
        return self.out(x)

class FlowTransformer(nn.Module):
    """Encoder-only transformer after Long et al. (3 layers, d_model 80, 8 heads, FF 512, dropout 0.1).
    Each scalar feature is embedded into its own token (x_i * W_i + b_i); mean pooling; linear head.
    Tokenisation, pooling and pre-LN are OUR design choices (not specified by Long et al.)."""
    def __init__(self, d=78, ncls=NCLS, d_model=80, heads=8, ff=512, layers=3, dropout=0.1):
        super().__init__()
        self.W = nn.Parameter(torch.randn(d, d_model) * 0.1)
        self.b = nn.Parameter(torch.zeros(d, d_model))
        layer = nn.TransformerEncoderLayer(d_model, heads, ff, dropout, batch_first=True, norm_first=True)
        self.enc = nn.TransformerEncoder(layer, layers, enable_nested_tensor=False)
        self.norm, self.head = nn.LayerNorm(d_model), nn.Linear(d_model, ncls)
    def forward(self, x):
        t = x.unsqueeze(-1) * self.W + self.b          # (B, d, d_model)
        t = self.norm(self.enc(t))
        return self.head(t.mean(1))

def build(arch, d=78):
    return {"dnn": DNN, "transformer": FlowTransformer}[arch](d)

def n_params(m):
    return sum(p.numel() for p in m.parameters()) + sum(b.numel() for b in m.buffers() if b.dtype.is_floating_point)

# ---------------------------------------------------------------- attacks (same logic as A3IDPS make_attacks)
def _loss(z, y, margin):
    if margin:
        oh = F.one_hot(y, z.shape[1]).bool()
        return z.masked_fill(oh, -1e9).max(1).values - z[oh]
    return F.cross_entropy(z, y, reduction="none")

def fgsm(model, x0, y, eps):
    x = x0.clone().requires_grad_(True)
    g, = torch.autograd.grad(_loss(model(x), y, False).sum(), x)
    return (x0 + eps * g.sign()).clamp(0, 1).detach()

def pgd(model, x0, y, eps, steps=20, restarts=3, margin=False):
    """Linf PGD; step size E/4 for the first half of the steps and E/16 afterwards (as in the A3IDPS code);
    returns the highest-loss iterate over all steps and restarts."""
    best_x, best_l = x0.clone(), torch.full((len(y),), -1e30, device=x0.device)
    for r in range(restarts):
        x = x0.clone() if r == 0 else (x0 + (torch.rand_like(x0) * 2 - 1) * eps).clamp(0, 1)
        for s in range(steps):
            alpha = (1.0 if s < steps // 2 else 0.25) * eps / 4.0
            x = x.detach().requires_grad_(True)
            g, = torch.autograd.grad(_loss(model(x), y, margin).sum(), x)
            x = torch.min(torch.max(x.detach() + alpha * g.sign(), x0 - eps), x0 + eps).clamp(0, 1)
            with torch.no_grad():
                l = _loss(model(x), y, margin)
                upd = l > best_l
                best_x[upd], best_l[upd] = x[upd], l[upd]
    return best_x.detach()

def run_attack(model, fn, X, y, dev, bs=4096, **kw):
    model.eval(); out = []
    for i in range(0, len(X), bs):
        xb = torch.as_tensor(X[i:i+bs], device=dev); yb = torch.as_tensor(y[i:i+bs], device=dev)
        out.append(fn(model, xb, yb, **kw).cpu().numpy())
    return np.vstack(out)

@torch.no_grad()
def predict(model, X, dev, bs=8192):
    model.eval()
    return np.concatenate([model(torch.as_tensor(X[i:i+bs], device=dev)).argmax(1).cpu().numpy() for i in range(0, len(X), bs)])

# ---------------------------------------------------------------- evaluation
def clean_eval(model, X, y, dev):
    p = predict(model, X, dev); present = sorted(np.unique(y).tolist())
    return {"acc": float(accuracy_score(y, p)),
            "macro_f1": float(f1_score(y, p, average="macro", labels=present, zero_division=0)),
            "weighted_f1": float(f1_score(y, p, average="weighted", zero_division=0)),
            "per_class_f1": {CLASS_NAMES[c]: float(f1_score(y == c, p == c, zero_division=0)) for c in present}}

def robust_eval(model, X, y, dev, eps_list, steps=20, restarts=3):
    """Worst-case protocol: a sample counts as robust only if it survives FGSM, PGD-CE and PGD-margin."""
    out = {}; present = sorted(np.unique(y).tolist())
    for e in eps_list:
        cf = predict(model, run_attack(model, fgsm, X, y, dev, eps=e), dev) == y
        cc = predict(model, run_attack(model, pgd, X, y, dev, eps=e, steps=steps, restarts=restarts, margin=False), dev) == y
        cm = predict(model, run_attack(model, pgd, X, y, dev, eps=e, steps=steps, restarts=restarts, margin=True), dev) == y
        w = cf & cc & cm
        out[str(e)] = {"fgsm": float(cf.mean()), "pgd_ce": float(cc.mean()), "pgd_margin": float(cm.mean()), "worst": float(w.mean()),
                       "worst_recall": {CLASS_NAMES[c]: float(w[y == c].mean()) for c in present}}
    return out

# ---------------------------------------------------------------- training (same recipe as fit_classifier_at)
def class_weights(y, cap=20.0):
    return np.minimum(compute_class_weight("balanced", classes=np.arange(NCLS), y=y), cap).astype("float32")

def fit(model, X, y, Xv, yv, dev, seed, cw, at_eps=None, lr=3e-4, batch=2048, max_epochs=60, patience=8,
        pgd_steps=10, val_n=0, ckpt=None, log=print, tag=""):
    """at_eps=None -> standard training. at_eps=e -> PGD-AT: every batch is [clean; PGD(eps=e, 10 steps, 1 restart, CE)].
    Early stopping on weighted-CE validation loss (+ FGSM validation loss for AT); lr halved every 4 non-improving epochs."""
    set_seed(seed); model.to(dev)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    cwt = torch.as_tensor(cw, device=dev)
    wce = lambda z, yy: (F.cross_entropy(z, yy, reduction="none") * cwt[yy]).mean()
    rng, n = np.random.RandomState(seed), len(X)
    best, best_state, wait, cur_lr = 1e9, None, 0, lr
    if val_n and val_n < len(yv):   # fixed random validation subset (early stopping only; final evaluation uses the full test set)
        vs = np.random.RandomState(123).choice(len(yv), val_n, replace=False); Xv, yv = Xv[vs], yv[vs]
    def val_loss(Xa, ya, bs=4096):   # batched: the full validation set does not fit through the transformer at once
        tot = 0.0
        with torch.no_grad():
            for j in range(0, len(Xa), bs):
                xb, yb = torch.as_tensor(Xa[j:j+bs], device=dev), torch.as_tensor(ya[j:j+bs], device=dev)
                tot += float((F.cross_entropy(model(xb), yb, reduction="none") * cwt[yb]).sum())
        return tot / len(Xa)
    start_ep = 0
    if ckpt and os.path.exists(ckpt):   # resume after a Colab disconnect
        c = torch.load(ckpt, map_location=dev, weights_only=False)
        model.load_state_dict(c["model"]); opt.load_state_dict(c["opt"]); best, best_state, wait, cur_lr = c["best"], c["best_state"], c["wait"], c["cur_lr"]
        rng.set_state(c["rng"]); start_ep = c["ep"] + 1
        log(f"[{tag}] RESUMED from epoch {start_ep} (best={best:.4f}, wait={wait})")
        if wait >= patience: start_ep = max_epochs
    for ep in range(start_ep, max_epochs):
        t0 = time.time(); perm = rng.permutation(n)
        for i in range(0, n - batch + 1, batch):
            idx = perm[i:i+batch]
            xt, yt = torch.as_tensor(X[idx], device=dev), torch.as_tensor(y[idx], device=dev)
            if at_eps is not None:
                model.eval(); xa = pgd(model, xt, yt, at_eps, steps=pgd_steps, restarts=1, margin=False)
                xt, yt = torch.cat([xt, xa]), torch.cat([yt, yt])
            model.train(); opt.zero_grad(set_to_none=True)
            wce(model(xt), yt).backward(); opt.step()
        t_train = time.time() - t0; model.eval(); t1 = time.time()
        vl = val_loss(Xv, yv)
        if at_eps is not None:
            vl += val_loss(run_attack(model, fgsm, Xv, yv, dev, eps=at_eps), yv)
        if vl < best - 1e-4:
            best, wait = vl, 0; best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            wait += 1
            if wait % 4 == 0:
                cur_lr *= 0.5
                for g in opt.param_groups: g["lr"] = cur_lr
        if ckpt:
            torch.save({"model": model.state_dict(), "opt": opt.state_dict(), "best": best, "best_state": best_state, "wait": wait,
                        "cur_lr": cur_lr, "rng": rng.get_state(), "ep": ep}, ckpt + ".tmp"); os.replace(ckpt + ".tmp", ckpt)
        if wait >= patience: break
        if (ep + 1) % 5 == 0 or ep <= 1:
            log(f"[{tag}] epoch {ep+1} val_loss={vl:.4f} best={best:.4f} (train {t_train:.1f}s + val {time.time()-t1:.1f}s)")
    model.load_state_dict(best_state); model.eval()
    return model

def collapse_check(clean, tag):
    bad = [c for c in ("Brute Force", "DoS/DDoS", "PortScan") if clean["per_class_f1"].get(c, 0.0) == 0.0]
    if bad: raise RuntimeError(f"[{tag}] COLLAPSED: F1=0 for {bad} - stop and inspect before continuing")
