# ts-lab

Time-series anomaly detection inference-time enhancement harness for [ts-platform](../ts-platform).

## Mission

Improve **stability** and **accuracy** of Qwen-VL-based time-series anomaly detection through inference-time techniques (self-refinement, self-consistency, chain-of-zoom, robust parsing) — **without retraining the model**.

This is a **harness** (Python decides control flow, LLM is called as a function), **not an agent framework**.

## Key References

- **Design doc**: [ts-platform/docs/design-vl-self-refinement.md](../ts-platform/docs/design-vl-self-refinement.md) ⭐ read this first
- **Discussion archive**: [ts-platform/docs/session-2026-04-25.md](../ts-platform/docs/session-2026-04-25.md)
- **Status**: Phase 1 foundation complete (2026-06-15) — types/metrics/client/loader landed; see [docs/api-migration-plan.md](docs/api-migration-plan.md) §8 + roadmap in [ts-platform design §9](../../ts-platform/docs/designs/design-api-inference-migration.md)
- **Progress log**: [docs/report/PROGRESS_REPORT.md](docs/report/PROGRESS_REPORT.md) — 开发工作日志（§3 每日详情 / §4 周报 / §5 当前状态与下一步），镜像 ts-platform 报告版式，随项目持续追加

## Project Structure

```
ts-lab/
├── techniques/
│   └── vl_self_refinement/      # current main line (7 techniques)
├── benchmarks/
│   ├── golden_dataset/          # data + annotations (pilot 50 samples)
│   ├── scripts/                 # audit / sample selection / kappa
│   └── run_benchmark.py
├── eval/                        # metrics + statistical comparison
├── docs/
│   └── experiments/             # per-experiment reports
├── notebooks/                   # exploration (throw-away)
└── tests/
```

## Quick Start

```bash
# install (editable)
pip install -e ".[dev]"

# run smoke tests
pytest tests/

# data audit (after backend/client SDK is extracted)
python -m benchmarks.scripts.audit

# benchmark (after golden dataset is ready)
python -m benchmarks.run_benchmark --technique baseline
```

## Development Status (2026-06-15)

| Track | Component | Status |
|---|---|---|
| A | Repo skeleton + push origin/main + docs 中文化 | ✅ |
| A | SDK route | ✅ selected e2: lab-local requests thin client first, formal ts-platform SDK later |
| A | `ts_lab.clients.ts_platform.TSPlatformClient` | ✅ minimal wrapper for auth / methods / inference / with-data / get_result |
| A | Type contract (`techniques/types.py`: InferResult/AnomalyInterval/Protocols, interval inclusive) | ✅ 2026-06-15 |
| A | Metrics aligned to ts_quality (`eval/metrics.py`: iou inclusive + point_f1 委托 + range_f1) | ✅ 2026-06-15 |
| A | Golden loader + lab adapter (`benchmarks/golden_dataset/loader.py`, `clients/ts_platform.py`) | ✅ 2026-06-15 |
| A | `baseline.detect` ✅ / benchmark runner (`run_benchmark.py`) | ✅ skeleton + `--mock` smoke; real run pending golden data |
| A | Statistical tests (`eval/compare.py`: paired_bootstrap/mcnemar/comparison_table) | ✅ 2026-06-15 |
| B | Data audit + Golden dataset (50 pilot) | 🔴 **critical-path bottleneck** (manifest samples=0) |
| C | ts-platform Issue 1 (response_format) | 🟡 spec ready, **direct implementation pending** (#36, half-day) |
| C | ts-platform Issue 2 (rendered image) | 🟡 spec ready, direct implementation (#4.2, half-day) |
| C | ts-platform Issue 3 (raw VL output) | 🟡 spec ready but **urgency reduced** — `vllm_client` already gracefully captures `raw_text`; only DB persistence missing |

> **Note**: ts-lab and ts-platform share a single maintainer. Track C does not require external issue filing — the `docs/track-c/` drafts now serve as design specs for direct implementation. See [TODO.md](TODO.md) §"本次会话关键发现" for full context.

## Technique Roadmap

Priority order (per design doc §15.6):

0. **robust_parser** Tier 1-4 ✅ done (Tier 5 needs only baseline `llm_rewrite_fn` — **no platform dep**)
1. **golden dataset (Track B)** 🔴 — critical-path bottleneck, prereq for everything
2. **baseline benchmark** — after golden dataset + `eval/compare`
3. **guided_json** — needs platform A1 (`response_format`)
4. **self_consistency / self_critique / format_locking / token_budget** — no platform dep, after baseline
5. **chain_of_zoom** — most promising but most complex, needs platform A3; **do last**

**Do NOT start chain_of_zoom first** — it depends on everything above.

完整两仓路线图（owner / 并行 / 关键路径，含对抗校验修正）见 [ts-platform/docs/designs/design-api-inference-migration.md](../../ts-platform/docs/designs/design-api-inference-migration.md) §9。

## Naming Convention

Repo named `ts-lab` (not `ts-vl-lab`) to allow future expansion beyond VL self-refinement. Current main line lives under `techniques/vl_self_refinement/`.

## Doc Boundary

- **ts-lab/docs/** — execution details (annotation spec, methodology, experiment reports)
- **ts-platform/docs/** — governance & design decisions (architecture, API specs)

Single source of truth — never copy across repos. Cross-link only.

## Contributing

Experiment reports go in `docs/experiments/YYYY-MM-DD-<technique>.md` using `docs/experiments/template.md`.
