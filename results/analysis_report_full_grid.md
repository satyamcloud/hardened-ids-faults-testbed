# Analysis report (generated; numbers are data-derived, wording of verdicts is mechanical)

Runs analysed: **96** of 96 planned. Cells with fewer than 3 replicates: 0 of 32 present (0 cells absent).
Models present: M1, M2, M3, M4.

> Replicates replay the SAME 1,000-request traffic sample. Between-replicate variance therefore reflects serving-layer timing and fault effects, not sampling of new traffic; inference generalises to repeated deployments of this workload, not to other traffic.

## Gates and sanity checks

| gate | model | value | threshold | passed | note |
|---|---|---|---|---|---|
| Gate 2: no-fault availability >= 0.99 | M1 | 1.0000 | 0.9900 | PASS | min over 12 no-fault runs |
| Gate 2: no-fault availability >= 0.99 | M2 | 0.9987 | 0.9900 | PASS | min over 12 no-fault runs |
| Gate 2: no-fault availability >= 0.99 | M3 | 1.0000 | 0.9900 | PASS | min over 12 no-fault runs |
| Gate 2: no-fault availability >= 0.99 | M4 | 1.0000 | 0.9900 | PASS | min over 12 no-fault runs |
| Sanity: pod-kill produces an outage | M1 | 1.0000 | 1.0000 | PASS | share of pod-kill runs with outage_s > 0 |
| Info: stray failures after the Under-fault window | M1 | 1.0000 | n/a | INFO | 1 of 12 pod-kill runs had a failed request after the fault window (stray stalls, not recovery) |
| Sanity: first failure near scheduled fault time | M1 | 31.2895 | n/a | PASS | median first-failure elapsed s (expected about warm-up + 1..3 s); pass if all in [28, 36] |
| Sanity: pod-kill produces an outage | M2 | 1.0000 | 1.0000 | PASS | share of pod-kill runs with outage_s > 0 |
| Info: stray failures after the Under-fault window | M2 | 0.0000 | n/a | INFO | 0 of 12 pod-kill runs had a failed request after the fault window (stray stalls, not recovery) |
| Sanity: first failure near scheduled fault time | M2 | 31.2926 | n/a | PASS | median first-failure elapsed s (expected about warm-up + 1..3 s); pass if all in [28, 36] |
| Sanity: pod-kill produces an outage | M3 | 1.0000 | 1.0000 | PASS | share of pod-kill runs with outage_s > 0 |
| Info: stray failures after the Under-fault window | M3 | 0.0000 | n/a | INFO | 0 of 12 pod-kill runs had a failed request after the fault window (stray stalls, not recovery) |
| Sanity: first failure near scheduled fault time | M3 | 31.4138 | n/a | PASS | median first-failure elapsed s (expected about warm-up + 1..3 s); pass if all in [28, 36] |
| Sanity: pod-kill produces an outage | M4 | 1.0000 | 1.0000 | PASS | share of pod-kill runs with outage_s > 0 |
| Info: stray failures after the Under-fault window | M4 | 0.0000 | n/a | INFO | 0 of 12 pod-kill runs had a failed request after the fault window (stray stalls, not recovery) |
| Sanity: first failure near scheduled fault time | M4 | 31.4123 | n/a | PASS | median first-failure elapsed s (expected about warm-up + 1..3 s); pass if all in [28, 36] |
| Sanity: every run recovered | M1 | 0.0000 | 0.0000 | PASS | runs whose service never answered again after the first failure (such runs are excluded from outage statistics) |
| Sanity: every run recovered | M2 | 0.0000 | 0.0000 | PASS | runs whose service never answered again after the first failure (such runs are excluded from outage statistics) |
| Sanity: every run recovered | M3 | 0.0000 | 0.0000 | PASS | runs whose service never answered again after the first failure (such runs are excluded from outage statistics) |
| Sanity: every run recovered | M4 | 0.0000 | 0.0000 | PASS | runs whose service never answered again after the first failure (such runs are excluded from outage statistics) |
| Info: stray failures in no-fault runs | M1 | 0.0000 | n/a | INFO | 0 of 12 no-fault runs had at least one failed request (check whether it is a lone stalled request) |
| Info: stray failures in no-fault runs | M2 | 2.0000 | n/a | INFO | 2 of 12 no-fault runs had at least one failed request (check whether it is a lone stalled request) |
| Info: stray failures in no-fault runs | M3 | 0.0000 | n/a | INFO | 0 of 12 no-fault runs had at least one failed request (check whether it is a lone stalled request) |
| Info: stray failures in no-fault runs | M4 | 0.0000 | n/a | INFO | 0 of 12 no-fault runs had at least one failed request (check whether it is a lone stalled request) |
| Gate 1 (serving part): served vs offline accuracy | M1/cw | 0.0090 | 0.0300 | PASS | served 0.0480 vs offline 0.0390; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M1/fgsm | 0.0078 | 0.0300 | PASS | served 0.1908 vs offline 0.1830; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M1/none | 0.0001 | 0.0300 | PASS | served 0.9911 vs offline 0.9910; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M1/pgd | 0.0004 | 0.0300 | PASS | served 0.0276 vs offline 0.0280; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M2/cw | 0.0019 | 0.0300 | PASS | served 0.1811 vs offline 0.1830; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M2/fgsm | 0.0009 | 0.0300 | PASS | served 0.9531 vs offline 0.9540; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M2/none | 0.0000 | 0.0300 | PASS | served 0.9780 vs offline 0.9780; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M2/pgd | 0.0029 | 0.0300 | PASS | served 0.9371 vs offline 0.9400; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M3/cw | 0.0001 | 0.0300 | PASS | served 0.0241 vs offline 0.0240; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M3/fgsm | 0.0072 | 0.0344 | PASS | served 0.4382 vs offline 0.4310; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M3/none | 0.0004 | 0.0300 | PASS | served 0.9956 vs offline 0.9960; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M3/pgd | 0.0018 | 0.0300 | PASS | served 0.0562 vs offline 0.0580; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M4/cw | 0.0028 | 0.0300 | PASS | served 0.1852 vs offline 0.1880; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M4/fgsm | 0.0000 | 0.0300 | PASS | served 0.9700 vs offline 0.9700; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M4/none | 0.0002 | 0.0300 | PASS | served 0.9868 vs offline 0.9870; tol = max(tau=0.03, 2 SE) |
| Gate 1 (serving part): served vs offline accuracy | M4/pgd | 0.0019 | 0.0300 | PASS | served 0.9531 vs offline 0.9550; tol = max(tau=0.03, 2 SE) |

## H1: hardening gain persists under correlated replica failure

Gain = mean over attack levels of [P(F1) of the PGD-AT model minus its undefended counterpart], i.e. estimated WITHIN each attack level and then averaged (an unblocked Welch test on 12 vs 12 pooled runs is dominated by the between-attack spread and has almost no power: this is a change to Section IV-E, which says Welch). CI: bootstrap within (model, attack) cells; p: Welch-Satterthwaite t-test of that stratified contrast (robust to unequal cell variances); Holm over the two primary tests (pod-kill, DNN and transformer). Primary pools all four attack levels; the adversarial-only pool (FGSM, PGD, C&W) is the sensitivity row.

| pool | arch | fault | contrast | n | gain | ci_lo | ci_hi | p | holm_p |
|---|---|---|---|---|---|---|---|---|---|
| all 4 attack levels | DNN | none | M2 - M1 | 12/12 | 0.4455 | 0.4451 | 0.4460 | 0.0000 | n/a |
| all 4 attack levels | DNN | podkill_all | M2 - M1 | 12/12 | 0.4363 | 0.4354 | 0.4371 | 0.0000 | 0.0000 |
| all 4 attack levels | TF | none | M4 - M3 | 12/12 | 0.3996 | 0.3994 | 0.3998 | 0.0000 | n/a |
| all 4 attack levels | TF | podkill_all | M4 - M3 | 12/12 | 0.3937 | 0.3932 | 0.3943 | 0.0000 | 0.0000 |
| adversarial only | DNN | none | M2 - M1 | 9/9 | 0.5986 | 0.5983 | 0.5990 | 0.0000 | n/a |
| adversarial only | DNN | podkill_all | M2 - M1 | 9/9 | 0.5859 | 0.5849 | 0.5869 | 0.0000 | 0.0000 |
| adversarial only | TF | none | M4 - M3 | 9/9 | 0.5357 | 0.5356 | 0.5359 | 0.0000 | n/a |
| adversarial only | TF | podkill_all | M4 - M3 | 9/9 | 0.5276 | 0.5269 | 0.5284 | 0.0000 | 0.0000 |

Mechanical verdict (gain > 0, CI excludes 0 and Holm p < .05 for both architectures under pod-kill): **criterion met**.

Does the fault change the gain? (gain under pod-kill minus gain without fault, bootstrap 95% CI). Because P = A x F, a fault that only removes requests shrinks the gain by about gain_none x (A_fault/A_none - 1); that approximate value is in the last column.

| arch | gain_pod_kill_minus_gain_none | ci_lo | ci_hi | approx_shrinkage_from_lost_availability |
|---|---|---|---|---|
| DNN | -0.0093 | -0.0103 | -0.0083 | -0.0072 |
| TF | -0.0059 | -0.0065 | -0.0052 | -0.0064 |

## H2: independence of fault and attack effects

Two-way ANOVA interaction per model: fault x attack on run-level weighted F1 (and on attack-class recall as the sensitivity analysis). Across models: attack x model on availability within the pod-kill condition. Holm over all interaction tests in the first table. Partial eta-squared is the effect size. With 3 replicates per cell, a non-significant interaction is weak evidence of absence; read eta-squared, not p alone.

| test | outcome | max_abs_diff | F | p | p_classical | eta2 | df1 | df2 | n | holm_p |
|---|---|---|---|---|---|---|---|---|---|---|
| M1: fault x attack | wF1 | 0.0023 | 3.6651 | 0.0705 | 0.0349 | 0.4073 | 3 | 16 | 24 | 0.2114 |
| M1: fault x attack | attack_recall | 0.0022 | 8.8306 | 0.0060 | 0.0011 | 0.6235 | 3 | 16 | 24 | n/a |
| M2: fault x attack | wF1 | 0.0015 | 0.7459 | 0.5492 | 0.5404 | 0.1227 | 3 | 16 | 24 | 0.5492 |
| M2: fault x attack | attack_recall | 0.0011 | 1.3831 | 0.2889 | 0.2839 | 0.2059 | 3 | 16 | 24 | n/a |
| M3: fault x attack | wF1 | 0.0036 | 71.9562 | 0.0005 | 0.0000 | 0.9310 | 3 | 16 | 24 | 0.0025 |
| M3: fault x attack | attack_recall | 0.0027 | 968.5487 | 0.0005 | 0.0000 | 0.9945 | 3 | 16 | 24 | n/a |
| M4: fault x attack | wF1 | 0.0024 | 6.9721 | 0.0005 | 0.0033 | 0.5666 | 3 | 16 | 24 | 0.0025 |
| M4: fault x attack | attack_recall | 0.0015 | 7.2700 | 0.0005 | 0.0027 | 0.5768 | 3 | 16 | 24 | n/a |
| pod-kill runs: model x attack | availability | 0.0016 | 1.5394 | 0.2094 | 0.1766 | 0.3021 | 9 | 32 | 48 | 0.4188 |

Mechanical verdict: **interaction statistically detectable but negligible in size (max_abs_diff below delta_f1)** (max_abs_diff = largest cell-mean difference in the outcome's own units; practical-relevance threshold delta_f1 = 0.01 is an analyst-assistant placeholder).

## H3: architecture

(a) Does the hardening gain differ between architectures? Difference of gains (transformer minus DNN), each gain stratified by attack level as in H1, per fault condition: bootstrap 95% CI and a Welch-Satterthwaite t-test of the contrast; Holm over the two fault conditions.

| fault | gain_TF_minus_gain_DNN | ci_lo | ci_hi | welch_df | p | p_holm_over_faults |
|---|---|---|---|---|---|---|
| none | -0.0459 | -0.0465 | -0.0454 | 9.9235 | 0.0000 | 0.0000 |
| podkill_all | -0.0426 | -0.0436 | -0.0415 | 8.4103 | 0.0000 | 0.0000 |

(b) Does the availability response to the fault differ between architectures? Pod-kill runs, run-level availability and outage duration, DNN (M1, M2) vs transformer (M3, M4). The adjusted model regresses on architecture and log median latency (per-request cost proxy). Architecture and latency are strongly collinear by construction (two architectures, one cost level each), so the adjusted coefficient is weakly identified and should be read with its VIF.

| outcome | TF_minus_DNN | ci_lo | ci_hi | welch_p | adjusted_arch_coef | adjusted_p | VIF | note |
|---|---|---|---|---|---|---|---|---|
| availability | 0.0002 | -0.0004 | 0.0008 | 0.4735 | n/a | n/a | 24.3481 | NOT IDENTIFIABLE: architecture and cost are collinear (VIF > 10); adjusted estimate suppressed |
| outage_s | 0.1361 | -0.5524 | 0.9051 | 0.7265 | n/a | n/a | 24.3481 | NOT IDENTIFIABLE: architecture and cost are collinear (VIF > 10); adjusted estimate suppressed |

## H4: hardening is free at serving time

Hardened minus standard, same architecture. Equivalence is declared if the 90% bootstrap CI lies within +-delta (delta_ms = 0.5 ms for latency, delta_outage_s = 2.0 s for outage; both are analyst-assistant placeholders). Latency uses no-fault runs only; outage and availability use pod-kill runs. Autoscaling behaviour is NOT measured (replica counts are not logged), so that part of H4 cannot be tested with this grid.

| arch | outcome | condition | diff | ci90_lo | ci90_hi | margin | equivalent | welch_p |
|---|---|---|---|---|---|---|---|---|
| DNN | lat_median_ms | none | 0.1022 | -0.2887 | 0.4882 | 0.5000 | True | 0.6871 |
| DNN | outage_s | podkill_all | 0.0767 | -0.4875 | 0.6886 | 2.0000 | True | 0.8389 |
| DNN | availability | podkill_all | 0.0001 | -0.0005 | 0.0007 | 0.0100 | True | 0.7856 |
| TF | lat_median_ms | none | -0.3961 | -0.9951 | 0.1469 | 0.5000 | False | 0.2946 |
| TF | outage_s | podkill_all | -0.8823 | -1.9995 | 0.1014 | 2.0000 | True | 0.2089 |
| TF | availability | podkill_all | 0.0004 | -0.0003 | 0.0011 | 0.0100 | True | 0.4368 |

Mechanical verdict: **equivalence NOT established on at least one row (this is lack of evidence for equality, not evidence of a difference)** (availability margin 0.01 is also a placeholder).

## Table IV candidate: primary outcomes by model and fault (mean over attack levels and replicates)

| model | fault | runs | availability | outage_s | P_F1 | P_recall | latency_median_ms |
|---|---|---|---|---|---|---|---|
| M1 | none | 12 | 1.0000 | 0.0000 | 0.3155 | 0.3001 | 4.3437 |
| M1 | podkill_all | 12 | 0.9837 | 7.0657 | 0.3110 | 0.2958 | 4.1760 |
| M2 | none | 12 | 0.9998 | 1.2407 | 0.7611 | 0.7648 | 4.4458 |
| M2 | podkill_all | 12 | 0.9839 | 7.1424 | 0.7472 | 0.7516 | 4.0831 |
| M3 | none | 12 | 1.0000 | 0.0000 | 0.3636 | 0.3479 | 6.4067 |
| M3 | podkill_all | 12 | 0.9838 | 7.6812 | 0.3576 | 0.3418 | 5.8306 |
| M4 | none | 12 | 1.0000 | 0.0000 | 0.7632 | 0.7611 | 6.0105 |
| M4 | podkill_all | 12 | 0.9842 | 6.7989 | 0.7514 | 0.7493 | 5.9458 |

## Offline-vs-served view: run-level weighted F1 by model and attack (no-fault runs)

| model | attack | wF1 | attack_recall | accuracy |
|---|---|---|---|---|
| M1 | cw | 0.0687 | 0.0544 | 0.0480 |
| M1 | fgsm | 0.1887 | 0.1472 | 0.1908 |
| M1 | none | 0.9911 | 0.9929 | 0.9911 |
| M1 | pgd | 0.0149 | 0.0060 | 0.0276 |
| M2 | cw | 0.1781 | 0.1373 | 0.1811 |
| M2 | fgsm | 0.9525 | 0.9741 | 0.9531 |
| M2 | none | 0.9779 | 0.9899 | 0.9780 |
| M2 | pgd | 0.9366 | 0.9590 | 0.9371 |
| M3 | cw | 0.0262 | 0.0184 | 0.0241 |
| M3 | fgsm | 0.3941 | 0.3542 | 0.4382 |
| M3 | none | 0.9956 | 0.9969 | 0.9956 |
| M3 | pgd | 0.0399 | 0.0208 | 0.0562 |
| M4 | cw | 0.1439 | 0.0856 | 0.1852 |
| M4 | fgsm | 0.9697 | 0.9895 | 0.9700 |
| M4 | none | 0.9867 | 0.9940 | 0.9868 |
| M4 | pgd | 0.9526 | 0.9757 | 0.9531 |