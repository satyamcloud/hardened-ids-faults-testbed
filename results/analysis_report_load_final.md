# Load-arm analysis (PGD only)

Runs: 48; models ['M1', 'M2', 'M3', 'M4']; loads [60, 120]; faults ['none', 'podkill_all']. n per cell 3-3.
Latency is queue-corrected (latency + sched_lag). Intervals are percentile bootstrap over runs; with 3 replicates replaying identical traffic they are coarse. Placeholders: equivalence margin ±10%.

## Gates

- **complete grid**: PASS - 48 runs, per-cell n = 3..3
- **offered rate ~ target**: PASS - offered/target 1.000..1.000 (client keeping up)
- **client not saturated**: FAIL - p99 sched lag max 168.1 ms; 1 of 48 runs >= 50 ms: M1_none_pgd_L120_rep2
- **clock gap pod vs host**: PASS - first send - t_load_ready = -0.9..0.7 s (large => WSL clock drift)
- **clean autoscaler start (2 replicas at t=0)**: FAIL - 11 of 48 runs started above 2 replicas; their replica metrics are set to NaN
- **no-fault runs available**: PASS - 24 runs
- **no overload at baseline (no fault)**: PASS - none

## Cell means (selected)

|                            |   avail_mean |   P_F1_mean |   p95_all_mean |   max_replicas_mean |   replica_seconds_mean |
|:---------------------------|-------------:|------------:|---------------:|--------------------:|-----------------------:|
| ('M1', 'none', 60)         |        1     |       0.015 |          5.548 |               2     |                841.095 |
| ('M1', 'none', 120)        |        1     |       0.015 |          6.48  |               3     |               1223.18  |
| ('M1', 'podkill_all', 60)  |        0.991 |       0.015 |          6.165 |               2     |                841.124 |
| ('M1', 'podkill_all', 120) |        0.992 |       0.015 |          4.676 |               2.333 |                944.554 |
| ('M2', 'none', 60)         |        1     |       0.94  |          5.494 |               2     |                841.149 |
| ('M2', 'none', 120)        |        1     |       0.939 |          4.173 |               2     |                841.128 |
| ('M2', 'podkill_all', 60)  |        0.993 |       0.933 |          5.618 |               2     |                841.096 |
| ('M2', 'podkill_all', 120) |        0.993 |       0.933 |          4.486 |               2     |                841.096 |
| ('M3', 'none', 60)         |        1     |       0.041 |          6.846 |               2.5   |                998.805 |
| ('M3', 'none', 120)        |        1     |       0.041 |          5.666 |               3     |               1228.31  |
| ('M3', 'podkill_all', 60)  |        0.991 |       0.04  |          7.029 |               3     |               1156.59  |
| ('M3', 'podkill_all', 120) |        0.99  |       0.04  |          6.19  |               3.5   |               1351.65  |
| ('M4', 'none', 60)         |        1     |       0.955 |          6.72  |               2     |                841.124 |
| ('M4', 'none', 120)        |        1     |       0.955 |          5.853 |               4     |               1611.96  |
| ('M4', 'podkill_all', 60)  |        0.993 |       0.948 |          6.984 |               2     |                841.055 |
| ('M4', 'podkill_all', 120) |        0.989 |       0.944 |          6.208 |               3     |               1181.59  |

## load effect (120 vs 60)

| scope | metric | estimate [95% CI] | note |
|---|---|---|---|
| M1/none | avail | -6.61e-06 [-1.98e-05, 0] |  |
| M1/none | P_F1 | 4.37e-05 [4.32e-05, 4.43e-05] |  |
| M1/none | p95_R | 0.932 [0.761, 1.36] x |  |
| M1/none | outage_bins_s | 0 [0, 0] |  |
| M1/none | fail_late | 0.333 [0, 1] |  |
| M1/none | replica_seconds | 1.33 [1, 2.36] x |  |
| M1/podkill_all | avail | 0.00107 [-0.000728, 0.00278] |  |
| M1/podkill_all | P_F1 | 7.05e-05 [4.39e-05, 9.68e-05] |  |
| M1/podkill_all | p95_R | 0.764 [0.691, 0.849] x |  |
| M1/podkill_all | outage_bins_s | -0.667 [-2, 1] |  |
| M1/podkill_all | fail_late | 3.67 [0, 9] |  |
| M1/podkill_all | replica_seconds | 1.11 [1, 1.37] x |  |
| M2/none | avail | 0 [0, 0] |  |
| M2/none | P_F1 | -0.00012 [-0.00012, -0.00012] |  |
| M2/none | p95_R | 0.759 [0.753, 0.766] x |  |
| M2/none | outage_bins_s | 0 [0, 0] |  |
| M2/none | fail_late | 0 [0, 0] |  |
| M2/none | replica_seconds | 1 [1, 1] x |  |
| M2/podkill_all | avail | 6.44e-06 [-0.000926, 0.00122] |  |
| M2/podkill_all | P_F1 | -5.53e-05 [-0.000964, 0.00114] |  |
| M2/podkill_all | p95_R | 0.784 [0.769, 0.802] x |  |
| M2/podkill_all | outage_bins_s | 0 [-0.667, 0.667] |  |
| M2/podkill_all | fail_late | 8 [-1.33, 21.7] |  |
| M2/podkill_all | replica_seconds | 1 [1, 1] x |  |
| M3/none | avail | 1.32e-05 [0, 3.97e-05] |  |
| M3/none | P_F1 | 7.5e-09 [-4.14e-06, 5.73e-06] |  |
| M3/none | p95_R | 0.829 [0.809, 0.845] x |  |
| M3/none | outage_bins_s | 0 [0, 0] |  |
| M3/none | fail_late | -0.333 [-1, 0] |  |
| M3/none | replica_seconds | 1.25 [1.06, 1.47] x |  |
| M3/podkill_all | avail | -0.00105 [-0.00236, 0.000582] |  |
| M3/podkill_all | P_F1 | -8.94e-06 [-9.25e-05, 0.00012] |  |
| M3/podkill_all | p95_R | 0.86 [0.814, 0.931] x |  |
| M3/podkill_all | outage_bins_s | 0.333 [0, 1] |  |
| M3/podkill_all | fail_late | 1 [-17.7, 23.3] |  |
| M3/podkill_all | replica_seconds | nan [nan, nan] x |  |
| M4/none | avail | 0 [0, 0] |  |
| M4/none | P_F1 | -0.0001 [-0.000102, -9.87e-05] |  |
| M4/none | p95_R | 0.855 [0.831, 0.88] x |  |
| M4/none | outage_bins_s | 0 [0, 0] |  |
| M4/none | fail_late | 0 [0, 0] |  |
| M4/none | replica_seconds | nan [nan, nan] x |  |
| M4/podkill_all | avail | -0.00404 [-0.00533, -0.00237] |  |
| M4/podkill_all | P_F1 | -0.004 [-0.00527, -0.00239] |  |
| M4/podkill_all | p95_R | 0.87 [0.862, 0.882] x |  |
| M4/podkill_all | outage_bins_s | 2 [2, 2] |  |
| M4/podkill_all | fail_late | 11.3 [2, 21.7] |  |
| M4/podkill_all | replica_seconds | nan [nan, nan] x |  |

## hardening cost (hard / std)

| scope | metric | estimate [95% CI] | note |
|---|---|---|---|
| DNN/none/L60 | p95_R | 0.989 [0.972, 1] x | equivalence margin +-10% (placeholder) |
| DNN/none/L60 | replica_seconds | 1 [1, 1] x | equivalence margin +-10% (placeholder) |
| DNN/none/L60 | outage_bins_s | 0 [0, 0] |  |
| DNN/none/L120 | p95_R | 0.806 [0.551, 0.984] x | equivalence margin +-10% (placeholder) |
| DNN/none/L120 | replica_seconds | 0.751 [0.423, 1] x | equivalence margin +-10% (placeholder) |
| DNN/none/L120 | outage_bins_s | 0 [0, 0] |  |
| DNN/podkill_all/L60 | p95_R | 0.953 [0.893, 1.01] x | equivalence margin +-10% (placeholder) |
| DNN/podkill_all/L60 | replica_seconds | 1 [1, 1] x | equivalence margin +-10% (placeholder) |
| DNN/podkill_all/L60 | outage_bins_s | -1 [-2.33, 0.667] |  |
| DNN/podkill_all/L120 | p95_R | 0.977 [0.884, 1.05] x | equivalence margin +-10% (placeholder) |
| DNN/podkill_all/L120 | replica_seconds | 0.901 [0.73, 1] x | equivalence margin +-10% (placeholder) |
| DNN/podkill_all/L120 | outage_bins_s | -0.333 [-1, 0] |  |
| TF/none/L60 | p95_R | 0.986 [0.964, 1] x | equivalence margin +-10% (placeholder) |
| TF/none/L60 | replica_seconds | 0.853 [0.727, 1] x | equivalence margin +-10% (placeholder) |
| TF/none/L60 | outage_bins_s | 0 [0, 0] |  |
| TF/none/L120 | p95_R | 1.02 [0.988, 1.05] x | equivalence margin +-10% (placeholder) |
| TF/none/L120 | replica_seconds | nan [nan, nan] x | equivalence margin +-10% (placeholder) |
| TF/none/L120 | outage_bins_s | 0 [0, 0] |  |
| TF/podkill_all/L60 | p95_R | 0.995 [0.971, 1.01] x | equivalence margin +-10% (placeholder) |
| TF/podkill_all/L60 | replica_seconds | nan [nan, nan] x | equivalence margin +-10% (placeholder) |
| TF/podkill_all/L60 | outage_bins_s | -1 [-1, -1] |  |
| TF/podkill_all/L120 | p95_R | 1.01 [0.928, 1.06] x | equivalence margin +-10% (placeholder) |
| TF/podkill_all/L120 | replica_seconds | nan [nan, nan] x | equivalence margin +-10% (placeholder) |
| TF/podkill_all/L120 | outage_bins_s | 0.667 [0, 1] |  |

## hardened-minus-standard gain

| scope | metric | estimate [95% CI] | note |
|---|---|---|---|
| DNN/none/L60 | F1_all | 0.924 [0.924, 0.924] |  |
| DNN/none/L60 | rec_all | 0.912 [0.912, 0.912] |  |
| DNN/none/L60 | P_F1 | 0.924 [0.924, 0.924] |  |
| DNN/none/L120 | F1_all | 0.924 [0.924, 0.924] |  |
| DNN/none/L120 | rec_all | 0.912 [0.912, 0.912] |  |
| DNN/none/L120 | P_F1 | 0.924 [0.924, 0.924] |  |
| DNN/podkill_all/L60 | F1_all | 0.924 [0.924, 0.924] |  |
| DNN/podkill_all/L60 | rec_all | 0.912 [0.912, 0.912] |  |
| DNN/podkill_all/L60 | P_F1 | 0.918 [0.918, 0.918] |  |
| DNN/podkill_all/L120 | F1_all | 0.924 [0.924, 0.924] |  |
| DNN/podkill_all/L120 | rec_all | 0.912 [0.912, 0.912] |  |
| DNN/podkill_all/L120 | P_F1 | 0.918 [0.917, 0.919] |  |
| TF/none/L60 | F1_all | 0.914 [0.914, 0.914] |  |
| TF/none/L60 | rec_all | 0.897 [0.897, 0.897] |  |
| TF/none/L60 | P_F1 | 0.914 [0.914, 0.914] |  |
| TF/none/L120 | F1_all | 0.914 [0.914, 0.914] |  |
| TF/none/L120 | rec_all | 0.897 [0.897, 0.897] |  |
| TF/none/L120 | P_F1 | 0.914 [0.914, 0.914] |  |
| TF/podkill_all/L60 | F1_all | 0.914 [0.914, 0.914] |  |
| TF/podkill_all/L60 | rec_all | 0.897 [0.897, 0.897] |  |
| TF/podkill_all/L60 | P_F1 | 0.908 [0.906, 0.908] |  |
| TF/podkill_all/L120 | F1_all | 0.914 [0.914, 0.914] |  |
| TF/podkill_all/L120 | rec_all | 0.897 [0.897, 0.897] |  |
| TF/podkill_all/L120 | P_F1 | 0.904 [0.903, 0.904] |  |

## arch effect (TF vs DNN, models pooled)

| scope | metric | estimate [95% CI] | note |
|---|---|---|---|
| none/L60 | avail | -6.61e-06 [-1.98e-05, 0] |  |
| none/L60 | P_F1 | 0.0203 [-0.442, 0.481] |  |
| none/L60 | p95_R | 1.23 [1.21, 1.24] x |  |
| none/L60 | outage_bins_s | 0 [0, 0] |  |
| none/L60 | fail_late | 0.167 [0, 0.5] |  |
| none/L60 | max_replicas | 0.25 [0, 0.75] |  |
| none/L60 | replica_seconds | 1.08 [1, 1.27] x |  |
| none/L120 | avail | 3.31e-06 [0, 9.92e-06] |  |
| none/L120 | P_F1 | 0.0203 [-0.44, 0.481] |  |
| none/L120 | p95_R | 1.23 [1, 1.37] x |  |
| none/L120 | outage_bins_s | 0 [0, 0] |  |
| none/L120 | fail_late | -0.167 [-0.5, 0] |  |
| none/L120 | max_replicas | 0.75 [-0.5, 1.5] |  |
| none/L120 | replica_seconds | 1.35 [1.01, 1.68] x |  |
| podkill_all/L60 | avail | 5.95e-05 [-0.00138, 0.00167] |  |
| podkill_all/L60 | P_F1 | 0.0201 [-0.438, 0.478] |  |
| podkill_all/L60 | p95_R | 1.21 [1.16, 1.25] x |  |
| podkill_all/L60 | outage_bins_s | 0.333 [-0.667, 1.17] |  |
| podkill_all/L60 | fail_late | 7.67 [2.5, 14.2] |  |
| podkill_all/L60 | max_replicas | 0.333 [0, 1] |  |
| podkill_all/L60 | replica_seconds | 1.11 [1, 1.38] x |  |
| podkill_all/L120 | avail | -0.00303 [-0.00415, -0.00185] |  |
| podkill_all/L120 | P_F1 | 0.0181 [-0.439, 0.477] |  |
| podkill_all/L120 | p95_R | 1.35 [1.27, 1.42] x |  |
| podkill_all/L120 | outage_bins_s | 1.83 [1.33, 2.33] |  |
| podkill_all/L120 | fail_late | 8 [-4.5, 21.3] |  |
| podkill_all/L120 | max_replicas | 1.17 [0.667, 1.83] |  |
| podkill_all/L120 | replica_seconds | 1.45 [1.27, 1.72] x |  |

## cost-matched (TF@60 vs DNN@120)

| scope | metric | estimate [95% CI] | note |
|---|---|---|---|
| none/standard | avail | -6.61e-06 [-2.65e-05, 1.32e-05] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| none/standard | P_F1 | 0.0255 [0.0255, 0.0255] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| none/standard | p95_R | 1.32 [0.899, 1.62] x | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| none/standard | outage_bins_s | 0 [0, 0] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| none/standard | fail_late | 0 [-0.667, 0.667] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| none/hardened | avail | 0 [0, 0] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| none/hardened | P_F1 | 0.0151 [0.0151, 0.0151] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| none/hardened | p95_R | 1.61 [1.6, 1.63] x | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| none/hardened | outage_bins_s | 0 [0, 0] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| none/hardened | fail_late | 0 [0, 0] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| podkill_all/standard | avail | -0.00086 [-0.00153, -0.000192] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| podkill_all/standard | P_F1 | 0.0252 [0.0252, 0.0252] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| podkill_all/standard | p95_R | 1.55 [1.4, 1.66] x | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| podkill_all/standard | outage_bins_s | 1 [1, 1] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| podkill_all/standard | fail_late | 8 [-1.67, 19.3] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| podkill_all/hardened | avail | -9.9e-05 [-0.00177, 0.00143] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| podkill_all/hardened | P_F1 | 0.015 [0.0134, 0.0165] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| podkill_all/hardened | p95_R | 1.58 [1.54, 1.61] x | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| podkill_all/hardened | outage_bins_s | 0.333 [0, 1] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |
| podkill_all/hardened | fail_late | -4.33 [-17.7, 6] | service-level cost ~ 2x per request, so TF@low ~ DNN@high in CPU terms (verify with calibration) |

## Hardening-cost equivalence on post-fault p95 latency (p95_R): 5/8 cells have the 95% CI inside ±10% (placeholder margin).
