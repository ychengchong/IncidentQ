# IncidentIQ five-class component classifier

**Decision.** Use `tuned-d24c3925841d` in the simulator. It had the best validation macro-F1 by 0.003 over the frozen backbone. That small difference does not establish superiority across capture sessions. The model assumes a single annotated crop from one of five classes. It cannot detect defects, identify unknown classes reliably or approve a product.

## Data and experiment

The [ElectroCom61 v2 audit](DATA_AUDIT.md) records the archive, split hashes, rights and crop rules. Only pilot rows entered these runs. Training used 764 crops from 13 inferred groups, validation 162 from four, and testing 131 from three. One validation group accounts for 146 crops. Test groups contributed 87, 42 and 2 crops. Group IDs approximate sessions. Physical items may recur. Interpret every result as descriptive.

All methods fit each RGB crop into 224 × 224 with bilinear resizing and centered padding in RGB (124, 116, 104). The classical baseline uses grayscale HOG with nine orientations, 16 × 16 cells, 2 × 2 blocks and L2-Hys normalization, then a balanced linear SVM. The neural models use pixels scaled to [0,1], ImageNet means (0.485, 0.456, 0.406) and standard deviations (0.229, 0.224, 0.225).

Training used seed 61, Windows x64, Python 3.12.16, six CPU threads, torch 2.10.0+cpu and torchvision 0.25.0+cpu. See [uv.lock](../uv.lock) for dependencies. Each neural training crop supplied one clean and one cached training-only view with rotation up to 8 degrees and brightness and contrast jitter of 10%. Frozen features through layer3 were reused. AdamW used batches of 32 and learning rates 0.001 for the head and 0.0001 for layer4. Head training peaked at epoch 9 of 10. Starting there, layer4 and head tuning peaked at epoch 4 of 5. Earliest ties won. Only layer4 and head state changed between saved models.

## Validation and routing

Minimize validation negative log likelihood over 801 logarithmically spaced temperatures from 0.01 to 100. Use the lowest observed calibrated score threshold attaining at least 95% empirical automatic precision, preserving ties. The fallback of 0.95 was unused. The target applies to the point estimate. Send lower scores and missed deadlines to review. Deadline checking measures completion time and does not interrupt a running forward pass.

| Model | Macro-F1 | Temperature | Threshold | Correct / automatic | ECE before → after |
|---|---:|---:|---:|---:|---:|
| HOG | 0.5937 | 0.70795 | 0.96735 | 1/1 | 0.1200 → 0.0661 |
| Frozen | 0.9775 | 0.62373 | 0.40112 | 158/162 | 0.0643 → 0.0172 |
| Tuned | 0.9805 | 1.16145 | 0.53289 | 159/162 | 0.0102 → 0.0089 |

The selected policy accepted all validation crops at **98.15% precision**. The 95% percentile interval was **81.25–100%** across 5,000 whole-group bootstrap draws with seed 61. Calibration and threshold fitting reuse these four groups. The estimate is optimistic and uncertain. HOG accepted one validation case, providing little evidence of reliable precision. ECE is top-label expected calibration error in ten equal-width bins.

## Held-out comparison

The policy fixed Gaussian blur at radius 2 pixels on each original crop before resizing. Both conditions use the same 131 crops. F1 and recall include reviewed predictions. Latency is wall time per crop after one warm-up per model, including preprocessing and scoring, excluding ZIP reads, blur generation and service overhead.

| Model | Input | Macro-F1 | Automatic | Errors / automatic | Coverage | ECE | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|
| HOG | Clean | 0.6858 | 6 | 0/6 | 4.58% | 0.1054 | 7.17 |
| HOG | Blur | 0.5908 | 12 | 0/12 | 9.16% | 0.0854 | 6.27 |
| Frozen | Clean | 0.9853 | 130 | 2/130 | 99.24% | 0.0184 | 22.69 |
| Frozen | Blur | 0.8715 | 131 | 16/131 | 100% | 0.0638 | 22.55 |
| Tuned | Clean | 1.0000 | 131 | 0/131 | 100% | 0.0057 | 22.76 |
| Tuned | Blur | 0.8894 | 124 | 9/124 | 94.66% | 0.0360 | 25.53 |

### Tuned model failures

Clean predictions were all correct. With blur, seven crops went to review, including five of the 14 errors. Automatic precision fell to 115/124 (92.74%, group bootstrap interval 82.05–100%). The clean bootstrap interval collapses to 100% because no observed group had errors. Neither interval supports a production guarantee.

Blurred confusion matrix with true classes in rows and predicted classes in columns. Clean recall was 100% in every row.

| True class | Battery | BJT | IR | Soil | Switch | Blur recall |
|---|---:|---:|---:|---:|---:|---:|
| Battery | 27 | 0 | 0 | 0 | 0 | 100% |
| BJT transistor | 0 | 28 | 0 | 0 | 0 | 100% |
| IR sensor | 0 | 0 | 27 | 0 | 0 | 100% |
| Soil moisture sensor | 0 | 1 | 3 | 18 | 0 | 81.82% |
| Tact switch | 1 | 8 | 1 | 0 | 17 | 62.96% |

The local gallery shows the eight highest-confidence errors. One blurred switch was automatically called a transistor at 97.93% confidence. Review volume alone misses confident mistakes. Keep the model and threshold fixed for incident comparisons and use development groups for scenario design. Avoid tuning on this test set.

## Run integrity

The [official torchvision initialization](https://download.pytorch.org/models/resnet18-f37072fd.pth) and generated files are under `artifacts/vision/`. See the [reproduction steps](../README.md#reproduce-milestone-2). The policy stores full-precision parameters. Training history, policy and test metrics are in `training.json`, `policy.json` and `test_metrics.json`. The latter includes all six confusion matrices, class recalls and interval estimates. Keep `failures.jpg` and test labels local.

| File | SHA-256 for this run |
|---|---|
| resnet18-f37072fd.pth | `f37072fd47e89c5e827621c5baffa7500819f7896bbacec160b1a16c560e07ec` |
| hog.npz | `247804e770d5d09277d121b05c421a8461b9e4dfaa00d7794fa8d88039dfc631` |
| frozen.pt | `e704209fa943fc0afd0b84adac011c2f9711e58b95d440b919371101e87c9c44` |
| tuned.pt | `d24c3925841d7f57bc30c49d8e06c18a88ea810aa5d4ac6c238a114b3eaa9fcc` |
| policy.json | `806f4a0ebd25941d01737c9d4631a50eb43d54f240d7d84e3d992135c3745e01` |
