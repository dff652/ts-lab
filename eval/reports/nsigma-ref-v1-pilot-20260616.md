# benchmark — nsigma-ref × v1-pilot

- 样本数 N：50（失败 0）
- 技术：`techniques/vl_self_refinement/nsigma-ref.py`

## 总体

| 指标 | 值 |
|---|---|
| F1 (Range, IoU=0.5) | 0.0424 |
| F1 (Range, IoU=0.3) | 0.1183 |
| F1 (Point) | — |
| Precision | 0.0484 |
| Recall | 0.0410 |
| Mean IoU (TP) | 0.0743 |
| Latency mean (ms) | 2.0000 |

## 按 data_type 分层

| data_type | N | F1@0.5 | F1@0.3 | Precision | Recall |
|---|---|---|---|---|---|
| continuous | 8 | 0.1250 | 0.1250 | 0.1250 | 0.1250 |
| noisy | 12 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| step | 30 | 0.0374 | 0.1638 | 0.0473 | 0.0349 |

## Failure cases（correct=False）

- `AI_20405E.PV` (step): F1@0.5=0.0000
- `FI_13201.PV` (step): F1@0.5=0.0000
- `FI_20501.PV` (step): F1@0.5=0.0000
- `FI_20802.PV` (step): F1@0.5=0.1429
- `FI_30201.PV` (step): F1@0.5=0.0000
- `FI_50101.PV` (continuous): F1@0.5=0.0000
- `FI_51004C.PV` (noisy): F1@0.5=0.0000
- `FV_12507.OUT` (noisy): F1@0.5=0.0000
- `IP6106A.PV` (step): F1@0.5=0.0000
- `IP6207A.PV` (step): F1@0.5=0.0000
- `IP6408A.PV` (noisy): F1@0.5=0.0000
- `LI_12901.PV` (step): F1@0.5=0.0000
- `LI_20508.PV` (step): F1@0.5=0.1481
- `LI_20541A.PV` (step): F1@0.5=0.0000
- `LI_20911A.PV` (continuous): F1@0.5=0.0000
- `LI_40202.PV` (step): F1@0.5=0.0000
- `LI_40701.PV` (noisy): F1@0.5=0.0000
- `LV_13001.OUT` (step): F1@0.5=0.0000
- `LV_20501.OUT` (step): F1@0.5=0.0000
- `P6101B_M02_V.PV` (noisy): F1@0.5=0.0000
- `P6101B_P01_V.PV` (noisy): F1@0.5=0.0000
- `P6104A_M02_T.PV` (step): F1@0.5=0.0000
- `P6104A_M02_V.PV` (noisy): F1@0.5=0.0000
- `P6108A_P01_T.PV` (step): F1@0.5=0.0000
- `P6110B_M02_V.PV` (step): F1@0.5=0.0000
- `P6115A_P02_V.PV` (noisy): F1@0.5=0.0000
- `P6203A_P02_V.PV` (continuous): F1@0.5=0.0000
- `P6301B_P01_T.PV` (step): F1@0.5=0.2857
- `P6405A_P01_T.PV` (step): F1@0.5=0.0000
- `PI_11001.PV` (step): F1@0.5=0.2000
- `PI_20416.PV` (noisy): F1@0.5=0.0000
- `PI_20801.PV` (noisy): F1@0.5=0.0000
- `PI_40102.PV` (step): F1@0.5=0.0000
- `PI_40201.PV` (noisy): F1@0.5=0.0000
- `PV_13201.OUT` (step): F1@0.5=0.0000
- `PV_50404.OUT` (step): F1@0.5=0.0000
- `TE_20405A.PV` (continuous): F1@0.5=0.0000
- `TI_11101.PV` (step): F1@0.5=0.0000
- `TI_12412B.PV` (continuous): F1@0.5=0.0000
- `TI_12811.PV` (continuous): F1@0.5=0.0000
- `TI_12831A.PV` (noisy): F1@0.5=0.0000
- `TI_12833B.PV` (step): F1@0.5=0.0000
- `TI_12952A.PV` (continuous): F1@0.5=0.0000
- `TI_13101.PV` (step): F1@0.5=0.2105
- `TI_20517.PV` (step): F1@0.5=0.0000
- `TI_30203.PV` (step): F1@0.5=0.0000
- `TI_50601.PV` (step): F1@0.5=0.0000
- `TV_12601.OUT` (step): F1@0.5=0.0000
- `YH075.OUT` (step): F1@0.5=0.1333
