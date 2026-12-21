# Benchmark report

[Machine-readable aggregates](benchmark.json) · [Model card](MODEL_CARD.md) · [Detector comparison](DETECTION.md) · [Investigation baseline](INVESTIGATION.md) · [Paired trials](RECOVERY.md)

![Fixed-time diagnoses and first-alert results](assets/benchmark.png)

## What changed in the release evaluation

| Task | Original measurement | Release verification |
|---|---:|---:|
| Tuned ResNet-18 macro F1, clean / blurred | 1.000 / 0.889 | 1.000 / 0.889, rerun from weights |
| Review alert recall | 73/75 | 73/75 |
| Rules, fixed summary, fixed RAG, graph | 74, 73, 74, 47 out of 75 | Same counts and confusion matrices |
| First-alert rules diagnosis | Unreported | 43/75 (57.3%) |
| Separate rules recovery | 30/30 | 30/30 |
| Healthy interventions in recovery | 0/10 | 0/10 |

The frozen policy was evaluated on 131 held-out component crops from three inferred groups in five classes. The release reran all six model and condition comparisons. All six confusion matrices matched. Blurring reduced automatic-route precision to 115/124. See [data risks](DATA_AUDIT.md) before interpreting the clean score. These are classification measurements on cropped objects.

## Station simulation

The incident experiment reuses 162 validation crops from four inferred groups. Each six-minute shift cycles through the shuffled pool four times and repeats 72 samples a fifth time. There are 72,000 requests across 100 shifts and only 162 underlying validation crops. These observations cannot establish generalization across factories. The [generator](../src/incidentiq/simulator/shifts.py) varies load, severity, onset and image blur. Seeds 3000–3099 use a balanced schedule shuffled with seed 61. Each intervention lasts 90 simulated seconds. The only healthy traffic here clears the original cutoff. Expect a noisier baseline on real lines.

The detector requires two consecutive eligible ten-second windows above a zero review-rate threshold. Eligibility requires ten requests. The first in-intervention confirmation counts as detection. Any alert on a healthy shift counts as a false positive. The confusion matrix has 73 true positives, two false negatives, zero false positives and 25 true negatives. Precision 100%, recall 97.3%, F1 98.65%, median confirmation delay 20 seconds. It missed one blur and one threshold shift. This replay checks the frozen rule. The original experiments also trained an isolation forest and autoencoder with seeds 61–63.

## Separate diagnosis task

The evaluation harness supplies a cutoff 60 seconds after injection, even on missed alerts. It gives the investigator a 180-second observation window without the injection name or labels. Ground truth is joined outside the investigator. Original local model decisions used Qwen2.5 1.5B Instruct Q4_K_M, constrained output and seed 61. Replay re-executes the methods and verifies prompt hashes. The original private replay also matched all 400 reports. Timings below are original p50/p95 wall milliseconds including local inference where applicable. The release JSON separately reports cached replay timing. No hosted API charges were incurred. Local hardware still has a cost.

| Method | Blur /25 | Threshold /25 | Timeout /25 | Fault accuracy | p50 / p95 ms | Model calls | Tool calls |
|---|---:|---:|---:|---:|---:|---:|---:|
| Rules | 24 | 25 | 25 | 98.7% | 1.64 / 2.11 | 0 | 0 |
| Fixed summary | 23 | 25 | 25 | 97.3% | 53.61 / 60.94 | 100 | 0 |
| Fixed RAG | 24 | 25 | 25 | 98.7% | 55.60 / 64.98 | 100 | 100 |
| LangGraph | 21 | 1 | 25 | 62.7% | 231.51 / 304.06 | 327 | 700 |

Every off-diagonal prediction was unknown. Each method correctly closed 24 healthy shifts and abstained once, with no healthy actions. The JSON stores sparse confusion matrices keyed by expected and predicted cause. Unlisted cells are zero. The fixed RAG tool count includes direct retrieval, while the graph uses MCP. Both lexical and hybrid search found the expected document in the first three results on 21/25 probes. The small corpus gives no evidence of a hybrid advantage.

### Why the reviewer matters

Rules directly check paired measurements and configuration invariants. The summary and RAG baselines also require deterministic support for a model vote. Using rules first is appropriate for these narrow faults. The graph can vary tool order and collect additional context, but every plan still collects all five evidence types. The extra review added latency and abstentions. An unknown vote cannot authorize a fallback action.

On both development threshold cases the investigator chose the threshold, the reviewer chose healthy and the retry repeated threshold. The graph retrieved a cause-specific guide and a prior drawn exclusively from healthy traffic. The prior is a plausible distraction. To test context sensitivity, a separate reviewer saw just the current evidence summary and class choices. Tool collection, runbook match, structured validation, retry budget and deterministic gate remained in place. The development pilot improved from 4/6 to 6/6 faults with no actions on two healthy shifts. This ablation also removed the proposed action and guide text from the reviewer prompt. It does not isolate a single cause. The variant is blocked on held-out cases and has no release accuracy claim. Use the v3 graph for supervised investigation experiments. Keep unresolved cases with engineers.

### Earlier decisions

Following the [specification](../TECH_SPEC.md#evaluation), the first-alert evaluation stops at the earlier of alert plus 20 seconds and the end of the intervention. It counts both missed alerts as failures. Rules correctly diagnosed 21 blur, one threshold and 21 timeout shifts. Of 30 abstentions, 11 lacked the full 180 seconds of history and 19 were unconfirmed threshold changes. The same-score counterfactual applies one cutoff to the last minute. An early window can straddle two configurations, so that count can differ from actual reviews. The next experiment should test time-aligned comparisons on new development shifts. Do not relax the evidence gate on these held-out cases.

## Paired recovery

Seeds 6000–6039 cover ten shifts per condition. Given a fixed-time rules report and simulated immediate operator approval, the controller compares the same 60 new requests in treated and untreated continuations. Require three healthy ten-second windows with at least ten requests, at most 5% reviews and zero timeouts, plus at least one unhealthy untreated window. Ten of ten trials recovered for each fault and zero of 30 controls passed. All ten healthy cases avoided intervention. This experiment excludes detection delay, real human response time and graph uncertainty. No combined alert-to-recovery percentage has been measured.

## Reproduce

After [native setup](deployment.md#native-development), keep PostgreSQL running. The following path needs no training archive, model weights, provider credentials or live model server.

```sh
uv run --no-sync python -m incidentiq.evaluation.retrieval
uv run --no-sync python -m incidentiq.evaluation.recovery
uv run --no-sync python -m incidentiq.evaluation.release
uv run --no-sync python -m incidentiq.evaluation.chart
```

The release command compares artifacts/release.json with release_replay in the [aggregate snapshot](benchmark.json), excluding volatile timings. The chart renders the reviewed snapshot. To regenerate the entire research pipeline use the [original reproduction guide](reproduce.md) in another checkout. To verify the original policy without replacing its report use `uv run --no-sync python -m incidentiq.evaluation.vision --output artifacts/m7-vision`. To repeat the reviewer pilot start the [local model](INVESTIGATION.md#record-locally) and run `uv run --no-sync python -m incidentiq.evaluation.investigation --blind-review --record`. Omit --record to verify that local pilot after stopping the model. New local generations can vary.
