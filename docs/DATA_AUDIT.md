# ElectroCom61 v2 audit

[Decision brief](DECISION.md) · [Reproduction commands](reproduce.md#reproduce-milestone-1)

## Source and rights

Faiyaz, Osmani, Rahman and Deepti, [ElectroCom61, version 2](https://doi.org/10.17632/6scy6h8sjz.2), Mendeley Data, 21 November 2024. The release and embedded dataset README specify [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The local sheets resize images and crop annotations. Preserve attribution and mark changes when sharing derivatives.

The Download All ZIP measured 143,726,165 bytes. Its SHA-256 was `4126bd257c47f4933c7227eea47a29d0a3b6ab1028bec1050a72637f9910202f`. The reader requires these exact bytes. If the publisher repackages the ZIP, review the contents and checksum before updating the pin.

## Findings

- 2,121 JPEGs at 640 × 640, each paired with a YOLO text file. The original train, valid and test directories contain 1,478, 438 and 205 photos respectively.
- The CSV lists 2,071 photos. All 50 unmatched images have 20241118 filename dates and paired labels. Retain them and record their IDs in `audit.json`. Use the archive's `data.yaml` name order and paired annotations for all 61 class IDs.
- 12,937 valid boxes, zero malformed rows, zero byte-identical photos and zero exclusions. Convert normalized center, width and height to outward-rounded pixel edges, add four pixels on each side and clip to the frame. Right and bottom bounds are exclusive.
- Compared all photo pairs using 64-bit perceptual hashes from low-frequency grayscale DCT coefficients. Visually reviewed all 25 candidates at Hamming distance ≤ 8. The pairs show similar layouts and viewpoints. Keep both images in the same group. This screen can miss larger viewpoint changes.
- No dependable physical-item or session identifiers. Merge consecutive filename timestamps up to 90 seconds apart across devices, keep all 189 untimed photos in one group and merge near-pair links transitively. Of 40 resulting groups, 24 spanned multiple upstream partitions. Reassign whole groups before cropping.

## Frozen pilot split

Seed 61 generates 5,000 candidate allocations of 28/6/6 groups. Minimize squared deviations from 70/15/15 for each pilot class and for photo counts, giving photo counts weight five. Require every pilot class in each partition. No model output enters selection. Counts below refer to boxes unless otherwise marked.

| Measure | Train | Validation | Test |
|---|---:|---:|---:|
| Groups | 28 | 6 | 6 |
| Source photos | 1,486 | 319 | 316 |
| All boxes | 9,205 | 1,905 | 1,827 |
| Distinct classes | 59 | 35 | 38 |
| 0 · 1.5 V battery | 159 | 25 | 27 |
| 7 · BJT transistor | 167 | 34 | 28 |
| 32 · IR sensor | 154 | 40 | 27 |
| 53 · Soil moisture sensor | 135 | 27 | 22 |
| 56 · Tact switch | 149 | 36 | 27 |
| **Pilot boxes** | **764** | **162** | **131** |

The five classes combine different shapes with coverage across multiple groups per split. Validation and test each have only two or three groups per pilot class. No source, SHA-256, capture group or flagged pair crosses partitions. These checks cannot prove generalization to unseen physical items. Full 61-class evaluation is unsupported by this partition.

The training contact sheet shows five groups per pilot class. Visual review found recognizable components, varied backgrounds, some naturally blurred views and neighboring objects near crop edges. Use paired clean and perturbed versions of the same input when measuring added blur. Keep synthetic tests out of model evaluation.

## Manifest integrity

Each row identifies a ZIP member, its hash, source, group, dimensions, annotation index, class, crop bounds, pilot eligibility and attribution. Use `splits.json` to verify the CSV hashes below. Keep test rows out of model development. The separation is by file and workflow, without OS access controls.

| CSV | SHA-256 |
|---|---|
| train | `05cdeab6c583265ae9451ba773c30592396b20dd754eaa0e96860cb564ebf894` |
| validation | `938e0326162238cfce7d65f0ad70304053c33f0840e73ad66ee19d84ec58a231` |
| test | `a855c00c1dd6957bdcf57147c416fb71f5d030c53f14918ccc42da388e05fff7` |
