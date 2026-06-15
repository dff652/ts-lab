# ts-lab 适配「远端 API 推理」行动计划

**日期**：2026-06-15
**状态**：Phase 1 地基已落地（2026-06-15，见 §8）；Phase 2/3 规划中（路线图见上游 §9）
**权威上游**：[ts-platform/docs/designs/design-api-inference-migration.md](../../../ts-platform/docs/designs/design-api-inference-migration.md)

> 本文档只放 **ts-lab 侧行动项**。背景、平台改动（方案 A）、集成架构（方案 C）以**权威上游文档为准**，此处不复制（遵循 design-vl-self-refinement §13 单一事实源）。

---

## 0. 一句话背景

生产只接入**远端 OpenAI 兼容端点**、不提供本地 GPU，故不能用 vLLM 加速。ts-lab 端**零 GPU 耦合**（只依赖 `requests`），全部技术与后端无关，调整集中在客户端落地 + 技术语义重构 + 模块化 + 选择性吸收现代模式。

## 1. 方案 B：ts-lab 改动

### B1. 收敛客户端 + 落地实现（解除 NotImplementedError）
- 以已实现的 `ts_lab/clients/ts_platform.py::TSPlatformClient` 为准，打**真实端点** `POST /api/v1/inference`（及 `/api/v1/inference/with-data`）。
- 把薄壳 `clients/ts_platform.py` 改为对其的薄封装（或删除），**废弃不存在的 `/api/v1/inference/external`**（平台 `inference_external.py` 实际挂在 prefix `/api/v1/inference`，文件名 "external" 指"对外推理 API"，非子路径）。
- 实现 `infer()`（带 `response_format` / `return_rendered_image` 透传到 `options.method_config`）、`health()`、`list_data_pool()`、`get_series()`、`get_results()`、`get_raw_model_output()`（依赖平台 A4）。

### B2.（重构语义）`guided_json` → provider 感知结构化输出
- 不再是「vLLM guided_json」，而是 `client.infer(response_format=ANOMALY_SCHEMA)`，由平台按 provider 翻译（平台 A1）。
- 自建 vLLM 端点上可用 → 解析失败率 ~5% → <0.1%；provider 不支持时自动退化到 robust_parser。benchmark 在「结构化输出 ON」下测。

### B3. robust_parser 升为**通用安全网**
- 已实现（Tier 1-4 + Tier5 框架，29 测试）。API-only 下无论 provider 是否支持结构化输出，它都是**始终在线**的兜底。定位从「一个技术」升级为「所有 provider 的默认防线」。

### B4. 成本/延迟感知
- self_consistency（N×）、chain_of_zoom（2×）、self_critique（额外一遍）在远端 API 下成倍放大调用 = 成本 + 延迟。须并发控制 + 预算计量；benchmark 在 F1 之外**并列 $/样本与延迟**。`token_budget` 语义转为**成本控制**。

### B5. 可复现性 + 重测 baseline（模型未定）
- 自建 vLLM 端点保留 `top_k=-1`/`min_p`/`seed` → greedy 可复现性 OK；跨 provider 差异更大 → `eval/compare.py`（paired_bootstrap / mcnemar）更重要。
- golden dataset manifest 必须**记录实际服务的模型名/版本**；baseline 须能在生产端点一键重跑。

### B6. chain_of_zoom
- 经平台 A3 拿到回传渲染图后，Round 2 zoom 由 ts-lab 本地渲染（注意 2× API 成本，见 B4）。

## 2. 方案 D：模块化设计（让技术可移植 / 可互换）

- **核心原则：技术写成后端无关纯函数，只依赖抽象 `infer` callable。** 当前 `baseline.detect(series_id, *, client=...)` 已用依赖注入。如此「沉淀」进平台 = 换注入对象（lab 注 REST client；平台注直接调 `call_external_qwen_api` 的薄封装），**技术逻辑零重写**。这是平台方案 C 能低成本落地的前提。
- 落地 `techniques/types.py`（TODO #41）：`TimeSeriesInput` / `AnomalyInterval` TypedDict + `Technique` Protocol + `InferClient` Protocol，替换现在的 `data: Any`。
- 增**轻量 orchestrator（Python 编排，非 LLM）**：按既定顺序串技术（baseline→guided_json+robust_parser→self_consistency→chain_of_zoom→self_critique）。`benchmarks/run_benchmark.py` 复用它做 ablation + cost-F1 Pareto；该 orchestrator 即未来平台 `self_refine` method 的原型——lab 与平台共享同一套技术函数 + orchestrator，只换 infer 后端。

## 3. 方案 E：Agent 理念 —— 保持 harness + 选择性吸收确定性模式

- **维持 Python 控制流**（design-vl-self-refinement §9 已论证：封闭域/高频/需可复现 → LLM 驱动 agent 是错的工具）。reflection=self_critique、voting=self_consistency、分解=chain_of_zoom、structured output=guided_json 等高价值「agent 模式」**已在 7 技术里**，只是 Python 编排。
- **API 时代值得新增的确定性现代模式**（提准确度/省成本，不丢可复现）：
  1. **置信度路由 / 级联(cascade)**：先跑便宜单遍（baseline + 结构化输出）；只对**低置信/歧义**样本升级到贵技术。直接缓解 API 成本成倍放大（B4）。置信信号：self-consistency 票数离散度、robust_parser 命中 tier、grounding bbox 面积占比、模型自评。
  2. **function-calling / 原生 structured outputs** 作为 guided_json 的**可移植**实现：跨 provider 比 vLLM guided_json 通用（B2 升级）。
  3. **LLM-as-judge** 形式化 self_critique（KEEP/REMOVE/REVISE + 强制「保守」约束）。
  4. （可选）**多 prompt / 多 provider 集成投票**：有多个端点时跨模型投票进一步降方差。
- **明确不做**：LLM 驱动的 ReAct/规划/动态工具选择（牺牲可复现/成本可控/可调试，与既定设计相悖；session-2026-04-25 已结论"三个月后再议"）。

## 4. Track-C 勘误

`docs/track-c/`（约 2026-04-26 写）已部分过时，以本文档 + 权威上游为准：
- **Issue 1**：前提「vLLM 原生 `extra_body.guided_json`」在 API-only 生产**失效**；改走 provider `response_format`（平台 A1）。引用的 `inference_external.py`/`gpu_algorithms/vllm_backend.py` 路径与现库不符。
- **Issue 2/3**：方向仍有效（渲染图回传 / raw 输出落库），落点改为平台 A3 / A4。
- 真实推理端点是 `POST /api/v1/inference`，**非** `/api/v1/inference/external`。

## 5. 排期（lab 视角）

- **Phase 1**：B1 + D 地基（`techniques/types.py` + 技术依赖抽象 `infer`）。
- **Phase 2**：B2 + B3 + E2/E3（结构化输出走 function-calling；self_critique 用 LLM-as-judge）。
- **Phase 3**：B4 + B6 + D orchestrator + E1 置信度级联。
- **横切**：B5 可复现性/重测；技术达标后按平台方案 C 沉淀。

## 6. 验证（lab 视角）

1. 现有 43 测试（mock 模式）保持绿；新增 client 透传字段断言测试（仿 `test_ts_platform_client.py`）。
2. 连通：`health()` 烟测 → `baseline.detect(series_id, client=<real>)` 对接生产端点 → 带 `response_format=ANOMALY_SCHEMA` 跑 guided_json 比对解析失败率。
3. 基准：`benchmarks/run_benchmark.py` 跑 baseline vs guided_json+robust_parser，`eval/compare.py` 出 CI + p 值，记录模型名/版本 + $/样本 + 延迟。
4. 模块化可移植性（D）：同一技术函数分别注入 lab REST client 与 stub 平台 client，断言两路返回一致。
5. 置信度级联（E1）：对照「全样本贵技术」与「级联」，验证 F1 持平/略升而 $/样本与延迟显著下降。

## 7. 分工与会话边界

- **本会话（ts-lab）**：推进方案 B（客户端收敛 + 落地实现）、D（`techniques/types.py` + orchestrator）、E（确定性模式吸收）。工作目录 `/home/ym/ilabel/dff/ts-lab`。
- **独立 ts-platform 会话**：实现平台侧方案 A（A1/A2/A5）。会话起点见权威上游文档 §8（含可粘贴 kickoff）。
- **契约对齐点**：两侧通过 `options.method_config["response_format"]` 对齐——ts-lab `infer()` 透传该字段，平台 A1 消费它。在平台 A1 落地前，ts-lab B1 可先按契约编程 + mock 测试，**不阻塞**。

### 平台侧「缺失 vs 优化」结论（摘要，详见上游 §7）
平台侧 Phase 1 **唯一真正"设计不支持"的新能力是 A1（response_format 透传）**；A2 纯优化（自建 vLLM 端点今天即可跑）；A5 大部分已支持（`default_inference_target` rc11 已有、GPU-less 启动已有），仅"并发 Semaphore 实装 + 429 重试覆盖"两个小项需补。

### Phase 1（ts-lab 部分）
- **B1**：收敛到 `TSPlatformClient`、打 `POST /api/v1/inference`、`infer()` 透传 `response_format`/`return_rendered_image`、实现 `health()`。
- **D 地基**：新建 `techniques/types.py`（TypedDict + `Technique`/`InferClient` Protocol）；确认技术只依赖抽象 `infer`（baseline 已是）。
- **不含**：guided_json 启用（Phase 2）、orchestrator（Phase 3）。

## 8. 实施进度（2026-06-15，ts-lab Phase 1 地基已落）

数据路线拍板：**本地 loader + with-data**（series_id → 本地 golden 取数 → `infer_with_data` → `normalize_result`）。

| 项 | 状态 | 落点 |
|---|---|---|
| D 类型契约 | ✅ | `techniques/types.py`（`AnomalyInterval`/`InferResult`/`InferClient`/`Technique`，区间 inclusive）；`robust_parser` re-export |
| B5 指标对齐 | ✅ | `eval/metrics.py`（`iou()` 改 inclusive、`point_f1` 委托 ts_quality、`range_f1`/`per_data_type` 本地）；`benchmark-methodology.md` 加区间语义节；`pyproject.toml` 加 `ts_quality>=0.6.3` |
| B1 类客户端 | ✅ | `ts_lab/clients/ts_platform.py`：vendor evaluator 健壮性（`(connect,read)` 超时、`submit_with_data`/`poll_result` 404+瞬时重试、`error_id` 分类）+ 新增 `response_format` 透传 / `health()` / `normalize_result()` |
| B1 lab 适配器 | ✅ | `clients/ts_platform.py`：`infer(series_id)` → 本地 loader + with-data + 归一化；`get_series`/`list_data_pool`/`health` 实装；`get_raw_model_output` 精确挂起（依赖平台 A4） |
| golden loader | ✅ | `benchmarks/golden_dataset/loader.py`（stdlib csv/json） |
| 2B 统计检验 | ✅ | `eval/compare.py`：`paired_bootstrap`/`mcnemar`/`comparison_table`（RC-8 口径） |
| Phase 3 runner 雏形 | ✅ | `benchmarks/run_benchmark.py`：动态加载技术 → loader 取样 → `detect` → metrics(per data_type) → compare → CSV+MD；`--mock` 离线冒烟；真跑待 golden 数据 |
| 测试 | ✅ | 新增 `test_metrics`/`test_loader_and_adapter`/`test_compare`/`test_run_benchmark`；`test_smoke`/`test_ts_platform_client` 扩展 |

**⚠️ 行为变更**：`iou()` 从 e-exclusive 改为 **inclusive**（对齐 ts_quality）。已更新测试 + `benchmark-methodology.md`；任何已记录 baseline 数字须重跑后才可比。

**验证**：全部 `py_compile` 通过 + inline 复现 pytest 用例全 PASS（本沙箱无 pip/pytest，未跑真 pytest）。请在真实 env：`pip install -e ../../ts_quality && python -m pytest -v`。

**下一步**：完整两仓更新后路线图（owner/并行/关键路径，含对抗校验修正）见权威上游 [design-api-inference-migration.md](../../../ts-platform/docs/designs/design-api-inference-migration.md) §9。ts-lab 侧三条可立即并行：**2A** golden dataset（关键路径瓶颈，仍 0 样本）、**2B** eval/compare 统计检验 ✅ **已实装**（`paired_bootstrap`/`mcnemar`/`comparison_table` + `tests/test_compare.py`，2026-06-15）、等平台 **2C** A1 落地接 guided_json。⚠️ 经对抗校验修正：robust_parser Tier 5 与 self_critique **不依赖平台 A4**，baseline 后即可做（A4 仅对历史查询 `get_raw_model_output`/`get_results` 有用）。
