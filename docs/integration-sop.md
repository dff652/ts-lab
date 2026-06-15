# ts-lab ↔ ts-platform 联调 SOP

**日期**：2026-06-15
**状态**：可执行
**关联**：[api-migration-plan.md](api-migration-plan.md) · [权威上游 design-api-inference-migration.md](../../../ts-platform/docs/designs/design-api-inference-migration.md)

> ts-lab 通过 REST 调用 ts-platform 做推理。本文件定义两类联调流程：**mock 联调**（CI 默认、无需平台）与 **real 联调**（连真实平台、手动/nightly）。

---

## 0. 两类联调

| | mock 联调 | real 联调 |
|---|---|---|
| 触发 | CI 默认、每次提交 | 手动 / nightly |
| 依赖 | 无（FakeClient / mock） | 真实 ts-platform + 已注册 provider |
| 目的 | 验证技术逻辑、客户端透传字段 | 验证端到端连通、指标、成本 |
| 门禁 | 始终运行 | `pytest.mark.skipif(not _platform_available())` |

mock 实现参考：`tests/test_ts_platform_client.py` 的 `_FakeSession`（按序返回预置响应）、`tests/test_loader_and_adapter.py` 的 `_S`（注入 session）+ `tmp_path` golden 夹具；baseline 注入 FakeClient（`tests/test_baseline.py`）。

## 1. real 联调前置

- 平台已注册指向**自建 OpenAI 兼容端点**的 `ExternalApiProvider` + `ModelEntity`（**模型必须 vision-capable**——payload 硬编码 `[image_url, text]`，无 text-only fallback）；或 dev 期用本地 vLLM。
- 环境变量：
  - `TS_PLATFORM_BASE_URL`（如 `http://192.168.199.126:8100`）
  - `TS_PLATFORM_API_KEY`（`ak-xxxxx`）

## 2. real 联调步骤

1. **健康门禁**：`GET {base_url}/api/v1/inference/methods` 带 `Authorization: Bearer` → 200 且返回含 `qwen`。pytest 用 `skipif(not available)` 跳过。
2. **冒烟（同步 inline 小样本）**：`client.infer_with_data(method="qwen", values, timestamps, async_mode=False, poll_timeout=60)` → 返回 `results[].annotations`。
3. **异步（CI 安全，推荐）**：`async_mode=True` → `submit_with_data` 拿 `run_id` → `poll_result(run_id, poll_timeout=600)`。轮询容忍前 3 次 404（DB 同步竞态）+ 瞬时网络重试。
4. **结构化输出联调**（依赖平台 A1）：`infer_with_data(..., response_format=ANOMALY_SCHEMA)` 透传到 `options.method_config["response_format"]` → 比对解析失败率（期望 ~5% → <0.1%）。
5. **raw 输出联调**（依赖平台 A4）：结果含 `raw_model_output` → 用 robust_parser 喂真实畸形样本验证 5 级 fallback。
6. **错误路径**（确认显式失败、不静默）：
   - 错 API key → `401 HTTPError`
   - 错 method → `400 HTTPError`
   - `len(values) != len(timestamps)` → 客户端 `ValueError`
   - 超时 → `TimeoutError`（带提示）
7. **基准对比**：用 `ts_quality.evaluation.calculate_combined_metrics` 算 F1（与平台 canonical 指标一致）；记录**模型名/版本 + $/样本 + 延迟**。
8. **留痕**：结果记 `docs/experiments/`；失败带平台返回的 `error_id` 便于跨系统排查。

## 3. 命令示例

```bash
# mock 联调（无需平台）
python -m pytest tests/ -v

# real 联调（连真实平台）
export TS_PLATFORM_BASE_URL="http://192.168.199.126:8100"
export TS_PLATFORM_API_KEY="ak-xxxxx"
python -m pytest tests/test_integration.py -v -s

# 手动冒烟
python -c "from ts_lab.clients.ts_platform import TSPlatformClient; \
import os; c=TSPlatformClient(os.environ['TS_PLATFORM_BASE_URL'], os.environ['TS_PLATFORM_API_KEY']); \
print(c.list_methods())"
```

## 4. 对端门禁（平台侧就绪状态）

| 联调步骤 | 依赖平台改动 | 就绪前 ts-lab 怎么做 |
|---|---|---|
| 1-3 baseline 连通 | external_api 路径（已有） | 立即可联调 |
| 4 结构化输出 | A1 `response_format` 透传 | mock 测试透传字段；real 等 A1 |
| 5 raw 输出 | A4 `raw_model_output` 暴露 | mock 喂构造畸形样本；real 等 A4 |

平台侧 A1/A4 进度见权威上游文档。两侧通过 `options.method_config["response_format"]` 契约对齐，可并行。

## 5. 复现要求

- golden dataset manifest 记录**实际服务的模型名/版本**（模型选型未定，跨 provider 行为有差异）。
- 指标统一用 ts_quality（区间 `[start,end]` inclusive-inclusive），不自造，保证与平台及「+3% F1 沉淀」判据可比。
