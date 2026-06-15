# Golden Dataset 审计 — v1-pilot（2026-06-16）

## 来源
- **标注**：`/home/share/黄金数据集测试项目-_20260428_144738_多测点标注结果.json`（506 条 / 98 点）
- **时序**：`/home/share/data/data100/<pointName>.csv`（device `root.zhlh_202307_202412.ZHLH_4C_1216`，1s 采样，+08:00；98/98 标注点 1:1 命中）
- **构建脚本**：`benchmarks/scripts/build_golden.py`（seed=42, n_out=1200）

## RC-1 七问
1. **数据从哪来**：生产 IoTDB 设备 ZHLH_4C_1216 导出 CSV（非公开集）。
2. **时间范围**：标注 2023-07-17 ~ 2024-11-06；时序覆盖 2023-07-19 ~ 2024-11-05（完整覆盖标注窗）。
3. **泄漏风险**：low（真实生产数据，非公开 benchmark，无训练集重叠风险）。
4. **标注者**：实质单标注人——`标注组长（终审&标注）` 501/506 条覆盖 95 点；`system` 仅 5 条 3 点；两者点级零重叠。
5. **标注质量门（kappa）**：**不可算**（无两人对同批独立重标）→ manifest `kappa_score=null`。若需 kappa，须另招第二独立标注人对 ≥30 条重标。
6. **异常定义**：标注类型 = 异常 / 跳变 / 数据中断（工业时序的上下文异常/突变/中断），非简单离群点。
7. **分布**：见下。

## v1-pilot 构成（50 样本，98 点中按 seed=42 抽，优先纳入稀有类型）
- **data_type（波形启发式）**：step 30 / noisy 12 / continuous 8
- **label_kind**：异常 154 / 跳变 132 / 数据中断 2（共 288 区间）
- **每样本**：per-point 全段 M4(min/max 保形) 降采样到 ~1200 点；标注墙钟时间 `searchsorted` 落到降采样轴 → 整数 index 区间 `[start,end]` inclusive（零时长标注→单点）。
- **落盘**：`samples/<point>.csv`（timestamp,value）+ `samples/<point>.label.json`（intervals/data_type/source/annotators）。

## 缺口 / 风险（影响结论解读）
- **无负样本**：98 点皆有标注 → 缺 no-anomaly 序列，**FP 率本轮不可度量**（manifest negative_samples=0）。
- **时间分辨率粗**：467 天 / 1200 ≈ 9.4h/点；分钟级跳变映射为单 index（M4 保形使极值仍可见，但边界精度有限）。后续可对短异常点用更大 n_out 或加窗细化。
- **data_type 为启发式**：非人工核定，分层报告仅供参考。
- **单标注人**：无 kappa；标注权威性依赖标注组长终审。

## 管道验证（真实数据，非 LLM 参考基线）
用 **n-sigma（3σ）参考检测器**经真实 runner 跑通全 50 样本（无需平台/Qwen）：
- 整体 **Range-F1@0.5 = 0.042**，@0.3 = 0.118，Precision 0.048 / Recall 0.041
- 分层：continuous 0.125 / step 0.037 / noisy 0.0
- 报告：`eval/reports/nsigma-ref-v1-pilot-20260616.{csv,md}`

**解读**：朴素离群检测几乎抓不到人工标注的上下文异常/振荡 → 这是**性能下限（floor）**，Qwen-VL baseline 应显著超过它。证明：数据集可被 ts-lab loader/runner/metrics 完整消费、指标算得出、per-data_type 分层可用。

## 下一步（需 ts-platform 在线）
真·Qwen-VL baseline F1 = 注册指向自建端点的 provider 后 `python -m benchmarks.run_benchmark --technique baseline --dataset v1-pilot`（真客户端走 `/api/v1/inference/with-data`）。Point-F1 需先 `pip install -e ../../ts_quality`。

## 可复现
`PYTHONPATH=. python -m benchmarks.scripts.build_golden --max-samples 50 --n-out 1200 --seed 42`（需 `/home/share` 源数据）。
