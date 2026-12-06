# hardened-ids-faults-testbed

Code, manifests, models and run-level results for the study *"Hardened but Not Dependable? Adversarially Trained DNN and Transformer Intrusion Detectors under Infrastructure Faults in a Kubernetes Serving Testbed"* (conference paper, under preparation).

Four intrusion detectors (M1 DNN standard, M2 DNN PGD-AT, M3 transformer standard, M4 transformer PGD-AT) are trained on CICIDS2017, exported to ONNX and served by ONNX Runtime + FastAPI in a single-node `kind` cluster. A replay client sends clean or adversarial flows while a Chaos Mesh pod-kill removes all serving replicas. Two arms were run:

* **Grid arm:** 4 models x {no fault, pod-kill} x {clean, FGSM, PGD, C&W} x 3 replicates = 96 runs of 420 s at 2 req/s.
* **Load arm:** 4 models x {no fault, pod-kill} x {60, 120 req/s} x 3 replicates = 48 runs of 420 s, PGD traffic only, open-loop generator, HPA 2-6 replicas.

## Layout

| Path | Contents |
|---|---|
| `training/` | `step1_train.py` (training + offline worst-case evaluation), `step2_export.py` (ONNX export and parity check), `make_traffic.py` (replay files), `hids_core.py` (models, attacks, training loop) |
| `checkpoints/matched10/` | The checkpoints that were served (PyTorch `.pt`, per-model evaluation JSON, training log) |
| `testbed/` | `ids-service` (FastAPI + ONNX Runtime, with the four `.onnx` files and `labels.json`), `traffic-replay` (2 req/s replay client and the open-loop load generator), Kubernetes manifests, HPA, Chaos Mesh fault, orchestrators |
| `analysis/` | `analyze_hids.py` (grid arm), `analyze_load.py` (load arm); `synthetic_tests/` generates fake data to test the pipelines only |
| `results/` | Run-level metrics (`run_metrics_*.csv`), analysis reports, run manifests (timestamps per run), `traffic_report.json` |
| `tools/verify_served_models.py` | Checks which checkpoint folder a set of `.onnx` files was exported from |

## Not included

* **CICIDS2017 data and the preprocessed `.npz`.** Obtain the dataset from its owners and preprocess it as described in the paper (78 flow features scaled to [0,1], five classes). Training needs that file.
* **The replay traffic files** (`traffic_sample.jsonl` and `adv_{fgsm,pgd,cw}_*.jsonl`). They derive from the dataset; regenerate them with `training/make_traffic.py`.
* **The raw per-request logs** (`*.jsonl.gz`). `results/run_metrics_*.csv` holds the per-run metrics computed from them.

## Reproducing

1. Train: `python training/step1_train.py --data <cicids npz> --out <dir> --models M1 M2 M3 M4 --seed 0 --train_frac 0.1 --eval_n 50000` (the served models used a stratified 10% subsample of the SMOTE-balanced pool and were evaluated on 50,000 test rows; these two flags are inferred from the class counts and `eval_rows` in `checkpoints/matched10/`, because the exact command line was not logged).
2. Export: `python training/step2_export.py --ckpt_dir <dir> --out testbed/ids-service/model --data <npz>`.
3. Build traffic: `python training/make_traffic.py --data <npz> --ckpt_dir <dir> --out testbed/traffic-replay`.
4. Build and load the images (`hids-service:v1` from `ids-service`, `hids-replay:v1` from `traffic-replay`, and `hids-load:v1` from `traffic-replay/Dockerfile.load` for the load arm) into a kind cluster created from `testbed/cluster-config.yaml`; install Chaos Mesh; apply `k8s-manifests.yaml`.
5. Grid arm: `python testbed/orchestrator_hids.py`. Load arm: `python testbed/orchestrator_load.py --loads 60 120`. Both resume from `run_manifest.json`.
6. Analyse: `python analysis/analyze_hids.py <results dir>` and `python analysis/analyze_load.py <results dir>`.

To confirm that served models match a checkpoint folder: `python tools/verify_served_models.py --onnx_dir testbed/ids-service/model --candidates matched10=checkpoints/matched10` (needs `training/hids_core.py` on the Python path).

## Caveats

* One training seed per model; offline differences of about 2 points between architectures are not an architecture effect.
* Replicates replay identical traffic, so confidence intervals reflect serving-layer variation only.
* In the load arm, 11 of 48 runs started with more than two replicas, so replica counts are not interpreted; five runs were repeated after a disturbed first block (the manifest holds the final runs).
* Defaults of `orchestrator_load.py` were set to the 60/120 req/s used in the study after the runs; the study itself passed the loads explicitly.
* Everything was run on one Windows machine; absolute latencies depend on it.

## Licence

No licence has been chosen yet; until one is added, all rights are reserved.
