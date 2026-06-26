# ts-lab — 开发工作日志

**项目**: ts-lab — 时序异常检测推理时增强 Harness
**时间范围**: 2026-04-26 至 2026-06-16（报告生成 2026-06-26）
**技术栈**: Python 3.10+ · pytest · numpy/pandas/sklearn · ts_quality 0.6.x · requests 薄客户端（无 GPU/不用 vLLM，生产走远端 OpenAI 兼容 API）

---

## 1. 项目整体进度

ts-lab 作为 ts-platform 生态的独立外部 R&D harness，在 6 个活跃工作日内从零搭到「Phase 1 地基完成 + v1-pilot 50 真实样本 + 首两个技术（baseline/robust_parser）落地 + 全链路用 n-sigma floor 跑通真实数据」。它的定位是**推理时增强 harness 而非 agent 框架**——由 Python 决定控制流、LLM 只当函数调用，目标是在不重训 Qwen-VL 的前提下，用 self-refinement / self-consistency / chain-of-zoom / robust parsing 等推理时技术提升「时序异常检测推理 → JSON 解析」的稳定性与准确度；技术验证达标（≥+3% F1, p<0.05）后再以平台 registry method + adapter 沉淀回 ts-platform。项目由**单人维护**（git 身份 dff652 / 窦丰丰 / ff.dou 为同一人，与 ts-platform 同一维护者），故 Track C 的平台配合改动无需走 issue tracker，可直接实装。6 月明确了**生产改接远端 OpenAI 兼容 API、零本地 GPU、不用 vLLM** 的新前提，ts-lab 端坚持「零 GPU 耦合、只依赖 requests」，把调整集中在客户端落地、技术语义重构与模块化，技术函数与后端无关，沉淀进平台时只换注入对象、逻辑零重写。

### 核心组件模块

| 模块 | 状态 | 说明 |
|------|------|------|
| 类型契约 `techniques/types.py` | **已完成** | 3 个 TypedDict（AnomalyInterval / TimeSeriesInput / InferResult）+ 2 个 Protocol（InferClient / Technique）；区间语义钉死 inclusive-inclusive，与 ts_quality 对齐；robust_parser/客户端均 re-export 单一事实源 |
| 评测指标 `eval/metrics.py` | **已完成** | `iou()`(inclusive) / `range_f1()`(Tatbul 2018 简化) / `per_data_type()` 实装；`point_f1()` 委托 `ts_quality.evaluation.calculate_combined_metrics`（平台 canonical 指标，保证 +3% F1 判据可比） |
| 统计检验 `eval/compare.py` | **已完成** | `paired_bootstrap()`（向量化重采样, seed=42, 1000 次）/ `mcnemar()`（免 scipy）/ `comparison_table()`（落定 RC-8 验收口径：delta_mean>0 且 CI 不含 0 且 McNemar p<0.05） |
| 平台客户端（薄壳） | **已完成** | `ts_lab.clients.TSPlatformClient`（vendor 自 ts-quality-evaluator 生产客户端）：connect/read 分离超时 + submit/poll 异步双段 + 404 容忍 + `normalize_result()`；`clients/ts_platform.py` lab 适配器走本地 golden |
| 黄金数据集 loader + 构建 | **已完成** | `loader.py` 纯 stdlib 读 `samples/<id>.csv`+`.label.json`；`build_golden.py` M4 降采样到 ~1200 点 + `searchsorted` 标注映射到 inclusive index 区间 |
| baseline | **已完成** | 83 行单次 Qwen-VL 推理（零增强对照基准），依赖注入 client，`InferenceFailure` 携 raw_text 衔接 robust_parser，mock 跑通 |
| robust_parser | **已完成** | Tier1-4 五级 fallback（308 行），`ParseFailure` 显式异常，Tier5 LLM 重写注入框架就绪待真实 LLM call |
| benchmark runner | **已完成（雏形）** | `run_benchmark.py` 全链路编排（动态加载技术 → loader 取数 → 逐样本评测 → 聚合 → 显著性）+ CSV/Markdown 报告 + `--mock` 离线冒烟 |
| 6 个待实装技术（stub） | **待实装** | guided_json / format_locking / token_budget / self_consistency / self_critique / chain_of_zoom 均为 `NotImplementedError` 占位，仅留接口与设计意图 |
| Track C 平台配合改动（spec ready） | **待启动** | Issue1 `response_format` 透传 / Issue2 渲染图回传 / Issue3 `raw_model_output` 落库——3 项 spec 完成、直接实装待启动（单人维护，无需提 issue） |

### 项目数据

- **提交规模**: 12 commits / 6 活跃日；当前分支 `feat/api-migration-phase1`，远程仓库 github.com/dff652/ts-lab。
- **源码 LOC**: techniques 710 行 · eval 294 行 · clients+ts_lab 573 行 · benchmarks 773 行（含数据脚本）；源码合计约 **2350 行**（连同 `tests/` 共约 3290 行）。
- **测试**: `tests/` 938 行，**83 个测试函数**（robust_parser 29 + baseline 8 + metrics/compare/loader/runner/client/smoke 余下 46）。
- **文档**: `docs/` 下 **14 份** Markdown（不含本报告自身；连同本报告 15 份）。
- **三轨状态摘要**: Track A 工程 = Phase 1 地基完成；Track B 数据 = v1-pilot 50 样本已落地；Track C 平台 = 3 项 spec ready、直接实装待启动。
- **7 件套进度**: 稳定性侧 4 + 准确性侧 3 共 7 件，当前**仅 baseline + robust_parser 已实装**，其余 6 个为 stub 占位。
- **当前里程碑（n-sigma 参考地板，统计 floor 非真 Qwen-VL）**: 全 50 样本跑通——Range-F1@0.5=**0.0424** / @0.3=**0.1183** / Precision **0.0484** / Recall **0.0410** / Mean IoU(TP) **0.0743**；按 data_type：continuous **0.125** / noisy **0.0** / step(F1@0.3) **0.164**。意义=证明 loader/runner/metrics/compare 全链路消费真实数据 OK，给后续真 baseline 一个统计下界对照。
- **关键决策（已拍板）**: env=o2（apt 装 python3-venv/pip，重建 .venv）· SDK=e2（requests 薄壳）· SOP=l2（自测+merge 两步，删影子/canary）· 生产改远端 API/无 GPU/不用 vLLM · harness-not-agent（不做 LLM 驱动 ReAct/规划）。
- **当前瓶颈**: ① 真 Qwen-VL baseline 待 ts-platform 联调（注册自建端点 provider + `pip install -e ../../ts_quality`）；② Track B 负样本缺口需补 5-10 条无异常序列（FP 率本轮不可测）；③ Track C Issue1（`response_format`）实装解锁 guided_json。

---

## 2. 开发日历

### 2026.04

| Mon | Tue | Wed | Thu | Fri | Sat | Sun |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| | | **1**<br>— | **2**<br>*(无提交)* | **3**<br>*(休息)* | **4**<br>*(休息)* | **5**<br>*(休息)* |
| **6**<br>*(休息)* | **7**<br>*(休息)* | **8**<br>*(无提交)* | **9**<br>*(无提交)* | **10**<br>*(无提交)* | **11**<br>*(休息)* | **12**<br>*(休息)* |
| **13**<br>*(无提交)* | **14**<br>*(无提交)* | **15**<br>*(无提交)* | **16**<br>*(无提交)* | **17**<br>*(无提交)* | **18**<br>*(休息)* | **19**<br>*(休息)* |
| **20**<br>*(无提交)* | **21**<br>*(无提交)* | **22**<br>*(无提交)* | **23**<br>*(无提交)* | **24**<br>*(无提交)* | **25**<br>*(休息)* | **26**<br>Day1骨架<br>三轨规划<br>文档中文化 |
| **27**<br>*(决策瘫痪期)* | **28**<br>— | **29**<br>— | **30**<br>— | | | |

### 2026.05

| Mon | Tue | Wed | Thu | Fri | Sat | Sun |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| | | | | **1**<br>*(无提交)* | **2**<br>*(休息)* | **3**<br>*(休息)* |
| **4**<br>*(无提交)* | **5**<br>*(无提交)* | **6**<br>待决问题剥离<br>lab环境+薄客户端 | **7**<br>Code Review三色复审<br>robust_parser首技术<br>o2/e2/l2拍板 | **8**<br>baseline实装<br>InferenceFailure异常<br>8单测mock跑通 | **9**<br>*(休息)* | **10**<br>*(休息)* |
| **11**<br>*(空窗)* | **12**<br>— | **13**<br>— | **14**<br>— | **15**<br>— | **16**<br>*(休息)* | **17**<br>*(休息)* |
| **18**<br>— | **19**<br>— | **20**<br>— | **21**<br>— | **22**<br>— | **23**<br>*(休息)* | **24**<br>*(休息)* |
| **25**<br>— | **26**<br>— | **27**<br>— | **28**<br>— | **29**<br>— | **30**<br>*(休息)* | **31**<br>*(休息)* |

### 2026.06

| Mon | Tue | Wed | Thu | Fri | Sat | Sun |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1**<br>*(空窗)* | **2**<br>— | **3**<br>— | **4**<br>— | **5**<br>— | **6**<br>*(休息)* | **7**<br>*(休息)* |
| **8**<br>— | **9**<br>— | **10**<br>— | **11**<br>— | **12**<br>— | **13**<br>*(休息)* | **14**<br>*(休息)* |
| **15**<br>API迁移地基<br>指标对齐ts_quality<br>2B统计检验+runner | **16**<br>/simplify质量清理<br>TrackB v1-pilot黄金集<br>n-sigma统计地板 | **17**<br>*(报告生成日前无提交)* | **18**<br>— | **19**<br>*(休息)* | **20**<br>*(休息)* | **21**<br>— |

---

## 3. 每日工作详情

### 4月26日（项目初建 + 三轨骨架一次性落地 + 文档体系 + 真实代码核查校准计划）— 3 commits, +2519/-386

> **阶段目标**: Day 1 把三轨（A 工程 / B 数据 / C 平台）的仓库骨架、7 件套技术占位、eval/benchmarks 框架与文档体系一次性搭齐，再据 ts-platform 真实代码把计划校准到「单人维护」现实。

一天三次提交：先一把 `git init` 落地 43 文件 / 2054 行的完整骨架（技术模块全是 `NotImplementedError`，只有 `iou()` 与 `ANOMALY_SCHEMA` 真正实装），再把 11 份文档统一中文化，最后把当天会话核查出的「同一人维护 ts-lab 与 ts-platform」「vllm_client 已 graceful 失败」等颠覆性发现写进 TODO 并据此重排任务。从无到有立住了 harness（非 agent）的定位、阻塞链与决策卡片。

**骨架搭建（commit `42eeae9`, 43 files +2054）**
- 建仓 `pyproject.toml`：name=`ts-lab`、`requires-python>=3.10`、依赖 pandas/numpy/requests/scikit-learn/matplotlib/pyyaml/pydantic，dev 组含 pytest/ruff/jupyter；`ts-platform-client` 依赖先注释掉（待 SDK 抽取），ruff line-length=100、pytest `pythonpath=["."]`。
- `README.md`（90 行）确立使命：用推理时技术（self-refinement/self-consistency/chain-of-zoom/robust parsing）在**不重训**前提下提升 Qwen-VL 异常检测的稳定性与准确度；显式声明「**是 harness 不是 agent 框架**」（Python 决定控制流、LLM 当函数调用）；附 Project Structure、Quick Start、Development Status 表、Technique Roadmap 优先级、Doc Boundary。
- `TODO.md`（333 行）作为**单一事实源**：项目定位、预期收益（乐观/中性/悲观三档）、阻塞链 ASCII 图、关键 Deadline 表、**RC-1 到 RC-10 十张决策卡片**（audit 七问 / Track B 路径 A-B-C / 50 样本分布目标 / kappa 质量门 / baseline-F1 决策树 / robust_parser 五级 fallback / 3 个 issue 规格 / F1 定义与统计要求 / golden 版本演化 / 沉淀 SOP）、按三轨编号的 #1-#34 任务清单、操作约定与「不要踩的坑」。
- 配套 `.gitignore`（42 行）+ 各级 `__init__.py`，`golden_dataset/samples/` 与 `audit/` 用 `.gitkeep` 占位。

**7 件套技术占位（techniques/vl_self_refinement/）**
- `techniques/README.md` 列出标准接口 `detect(data, params) -> list[dict]`（返回 `{"interval":[s,e],"type","reason"}`）与八个文件的优先级 / Blocked-on 表。
- 稳定性侧：`robust_parser.py`（54 行，定义 `parse()` + Tier1-5 五个 `_try_*` 私有函数全 stub）、`guided_json.py`（40 行，**唯一实装的常量 `ANOMALY_SCHEMA`** JSON Schema，`detect()` 仍 stub 标注 blocked on Issue 1）、`format_locking.py`（含 `EXAMPLE_OUTPUT` 示例常量）、`token_budget.py`（写明 max_tokens=512 截断 → `vllm_client.py:303` 报错的痛点与启发式映射表）。
- 准确性侧：`self_consistency.py`（N=5 采样 + IoU 投票签名，引 Wang 2022）、`self_critique.py`（两轮 KEEP/REMOVE/REVISE，引 Madaan 2023）、`chain_of_zoom.py`（45 行，全图检测+缩放确认两轮，引 §3.4，反复警告「**最复杂、依赖最多，不要第一个做**」、blocked on Issue 2）。
- `baseline.py`（21 行）单次 Qwen-VL 调用占位，blocked on backend/client SDK 抽取。八个模块的 `detect()` 一律 `raise NotImplementedError`，只留接口与设计意图。

**eval / benchmarks 框架**
- `eval/metrics.py`（71 行）：**唯一带可运行实现的源文件** —— `iou()` 区间交并比已实装（含 doctest）；`point_f1()` / `range_f1()`（Tatbul 2018 简化、IoU 阈值 0.3+0.5）/ `per_data_type()` 为 stub。文件头注明「定义以 `docs/benchmark-methodology.md` 为准，改定义必须同步该文档 + 重跑 baseline」。
- `eval/compare.py`（54 行）：`paired_bootstrap()`（1000 次重采样、seed=42）、`mcnemar()`、`comparison_table()` 三个统计函数签名，强调「没有正确统计，任何 technique 都没意义」。
- `benchmarks/run_benchmark.py`（48 行）CLI runner：`--technique`/`--dataset` 参数 + `run()`/`_load_technique()`/`_load_dataset()` 骨架。
- `benchmarks/scripts/` 四脚本：`audit.py`（79 行，RC-1 七问拆成 `q1`-`q7` 函数 + GO/NO-GO 说明）、`sample_selector.py`（分层抽样 50）、`kappa_calc.py`（segment-level Cohen's kappa）、`coverage_check.py`（分布覆盖检查）。
- `benchmarks/golden_dataset/manifest.json` 占位 schema：version=`v1-pilot`、samples=0、`data_type`/`density`/`length` 分布与 `kappa_score`/`leakage_risk` 全为 null，notes 标「Skeleton only」。

**文档体系 + Track C 草稿**
- `docs/` 一次建齐执行类文档：`README.md`（文档边界：ts-lab 管执行细节、ts-platform 管治理设计）、`golden-dataset.md`（schema + 版本历史 + 分布目标表）、`annotation-spec.md`（异常类型 spike/dip/drift/level_change/pattern_break/flatline + 边界规则 + 置信度尺度 + kappa 质量门）、`benchmark-methodology.md`（**F1 定义权威文档**：Range-F1 主 / Point-F1 次 / Mean IoU + 统计显著性强制要求 + 样本量 300 配对 + 20% holdout）、`reproducibility.md`（run manifest schema + pre-run checklist + 确定性陷阱 + 版本化策略）。
- `docs/experiments/` 立模板：`template.md`（Setup/Question/Method/Result 含 overall+by-data_type 双表/Conclusion/Next）+ `README.md` 命名规范与空索引。
- Track C 三份 issue 草稿（RC-7 规格，5 段式：背景/必需改动/验收/代码指引/lab 依赖）：`issue-1-response-format.md`（101 行，`response_format` 透传到 vLLM `extra_body.guided_json`，解锁 guided_json，估 10-20 行）、`issue-2-rendered-image.md`（渲染图回传，解锁 chain_of_zoom）、`issue-3-raw-output.md`（results 表加 `raw_model_output`，解锁 robust_parser Tier5 + self_critique）。
- `tests/test_smoke.py`（55 行）5 个冒烟测试：三组 import 健全性 + `test_iou_basic`（验 iou 对称性等 5 个断言）+ `test_guided_json_schema_shape`（验 ANOMALY_SCHEMA 结构）。

**文档全量中文化（commit `401927f`, 11 files +359/-360）**
- 11 份文档（README / annotation-spec / benchmark-methodology / golden-dataset / reproducibility / experiments×2 / track-c×4）正文统一转中文，技术标识符 / 代码 / `file:line` 引用保留英文。
- `docs/track-c/README.md` 顺手改为**单人维护视角**：删掉「提 issue tracker / 与平台团队同步」流程，改为「直接在 ts-platform 实现 → 跑测试 commit push → 回 ts-lab 去掉 Blocked-on」；三个 issue 的 14/21 天 deadline 改为半天 / 半天 / 1-2 小时实际估时，注明草稿改作「ts-platform 改动设计 spec」。

**真实代码核查 + 计划校准（commit `405924f`, 3 files +106/-26）**
- `TODO.md` 新增 §「本次会话关键发现」记录颠覆性事实：① **同一人维护 ts-lab 与 ts-platform** → Track C「提 issue 等合并」流程作废、改直接实装；② ts-platform 在私有 Atlassian 栈（Bitbucket 5.1.4 + Jira 7.4.1），`gh` CLI 不适用；③ ts-lab 已推 `github.com/dff652/ts-lab`。
- **草稿与现实出入**（核查 ts-platform 真实代码后修正）：`vllm_backend.py` 实际在 `adapters/` 而非 `gpu_algorithms/`（路径误写）；`vllm_client.py:303-339` **解析失败时已 graceful 返回** `VLLMResult(success=False, raw_text=..., error_code=ERR_PARSE)`，原始文本已捕获、非草稿所述 hard error → **Issue 3 紧迫性大降**；`backend/tests/examples/client.py` 已是 509 行 SDK 半成品 + `example_api_usage.py` 390 行已跑通 → Track A 抽取有现成起点。
- 据此重排任务：`#1` ✅（push origin/main）、`#2` `[~]`blocked（本机无 pip/venv/conda）、`#4` 改「直接实装」拆 #4.1-#4.3、`#5`（平台同步会议）作废；新增 `#35`（Python 环境 o1/o2/o3/o4）、`#36`（Issue 1 实装四步计划）、`#37`（RC-10 决策 l1/l2/l3）、`#38`（issue-3 修订，已完成）、`#39`（SDK 路线 e1/e2）；列出 e/l/env/j 四个待用户拍板问题。
- `README.md` Development Status 表 C 项从「not filed」改「spec ready, urgency reduced」，并加注单人维护说明；`docs/track-c/issue-3-raw-output.md` 背景段补 2026-04-26 现状：`raw_text` 已捕获、仅缺 DB 持久化 + API 暴露，本 issue 从「保住原始文本」降级为「把已捕获文本沉淀到存储」。

### 5月6日（待决问题剥离 pending-decisions + lab 环境就绪 + ts_platform 薄客户端）— 2 commits, +345/-30

> **阶段目标**: 把 env / SDK / SOP 三项待决问题独立成「选项+推荐+连锁动作」可一次拍板的决策单元，并按 e2 路线搭起 lab-local 的 ts-platform 薄客户端，解锁后续 baseline 实验。

上午先给三项卡脖子决策做了一份可勾选的「拍板清单」，下午就照 `o2 + e2 + l2` 把环境、客户端、SOP 一次落地——`ts_lab.clients.ts_platform.TSPlatformClient` 薄壳带着 4 个单测进仓库，README/TODO 状态表同步翻篇。

**决策剥离（commit 8d77c18，docs）**
- 新建 `docs/pending-decisions.md`（88 行），把 `TODO.md` §"待决问题"瘦身为一行引用，正文独立成可一次过批的决策单元。
- 决策 1 **Python 环境（TODO #35，阻塞 pytest #2）**：列 o1 (curl 装 uv，无 sudo) / o2 (apt 装 python3.12-venv + python3-pip) / o3 (docker) / o4 (跳过 pytest 直进 #36) 四选项的优缺点表，本机现状记为「Python 3.12.3 裸装，无 pip/venv/conda」，推荐 o1。
- 决策 2 **SDK 抽取路线（TODO #39，阻塞 baseline）**：e1 (把 examples/client.py 509 行提升为正式 `backend/client/` package，2-3 天) vs e2 (ts-lab 内先写 requests 薄壳，半天)，默认建议 e2 以避免在未验证的 API surface 上投 sunk cost。
- 决策 3 **RC-10 沉淀 SOP（TODO #37）**：l1 (全保留六步) / l2 (砍成「自测→merge」两步) / l3 (折中，保留 feature flag + 简化影子) 三选项，按 ts-platform 是否有外部用户给推荐。
- 文末附**勾选模板**（`环境/SDK/SOP` 三行）+ **拍板后连锁动作表**（每个选项结果对应一组立即动作，如 e2→新建 `ts_lab/clients/ts_platform.py`、l2→删除 #32/#33）+ 历史段，方便一次过批。
- `TODO.md` 同步：待决问题表压缩成一行选项摘要 + 指向 pending-decisions.md，文档索引新增该文件条目，决策日志补一条剥离记录。

**lab 环境就绪（commit 4bb30e2，env=o2）**
- env 实际按 **o2** 拍板执行：系统装 `python3-pip` + `python3-venv`，重建 `.venv`（最小依赖 `pytest` + `numpy`），`pytest tests/ -v` 跑通 34 项（5 smoke + 29 robust_parser）。
- `TODO.md` 把「本机环境现状」整节改写：旧的"无 pip/无 venv，pytest 卡环境"标失效，#35 / #2 标完成。
- `pyproject.toml`：`[tool.setuptools.packages.find]` 的 include 增列 `ts_lab*` 并加 `namespaces = false`，让新包被打包发现。

**ts_platform 薄客户端实装（commit 4bb30e2，SDK=e2）**
- 新建 `ts_lab/` 包：`ts_lab/__init__.py`、`ts_lab/clients/__init__.py`（导出 `TSPlatformClient` / `TSPlatformError`）、核心 `ts_lab/clients/ts_platform.py`（156 行）。
- `TSPlatformClient`：构造默认 `base_url=http://localhost:8100` 拼 `/api/v1`、`timeout=600`、可注入 `requests.Session`；`use_api_key()` 与 `login(admin/admin123)` 两种取 token 方式。
- 推理面覆盖 `list_methods()` / `infer()`（支持 data_source_id / options / external_task_id / callback_url / `async=true` 后缀）/ `infer_with_data()`（直接传 values+timestamps，带等长校验）/ `get_result(run_id)`。
- 内部 `_headers()` 自动挂 `Bearer` token；`_get/_post` 统一走 `_handle()`，对 ≥400 响应抽取 `detail` 抛 `TSPlatformError`；`_build_payload()` 为静态纯函数便于直接单测。
- 模块 docstring 明确写清这是 e2 路线的「lab-local 薄壳」，故意不让它长成正式平台 SDK，待 lab API surface 稳定后再 promote/refactor。

**测试（commit 4bb30e2）**
- 新建 `tests/test_ts_platform_client.py`（53 行，4 个测试）：`test_build_payload_minimal`（最小 payload 形状）、`test_build_payload_optional_fields`（data_source_id / options / external_task_id / callback_url 透传）、`test_headers_include_bearer_token`（API key → Bearer 头）、`test_with_data_length_validation`（values/timestamps 不等长抛 ValueError "same length"）。

**决策拍板与状态同步（commit 4bb30e2）**
- `docs/pending-decisions.md` 三项各补「结论」段并填勾选模板为 `o2 + e2 + l2`：env=o2（系统 venv + 最小依赖）、SDK=e2（requests 薄壳，正式 SDK 延后）、SOP=l2（自测 + merge 两步，单人无外部用户砍掉影子/canary）；连锁动作表把 o2 标 ✅ 已完成。
- `TODO.md`：#40 拍板项标 `[x]`（按 o2+e2+l2 执行），新增 #47（建可测试 `TSPlatformClient` 薄壳，已 `[x]`），#46 薄壳骨架更新；决策日志补 rebase 合入 lab-local 客户端、保留 `o2+e2+l2` 不回退到旧 `o1+e2+l3` 的记录。
- 复核 ts-platform **v2.0.4**：记下 `call_qwen_vllm`/`call_vllm_api` 暂未支持 `response_format` / vLLM `guided_json`（影响 Issue 1 #36），Issue 1/2 未落地、Issue 3 部分能力已有，仍需按 lab 需求校准 API surface。
- `README.md`「Development Status」状态表更新到 2026-05-07：SDK route 标 ✅ 选定 e2、`TSPlatformClient` 标 ✅（覆盖 auth/methods/inference/with-data/get_result），baseline runner 仍 🔴。

### 5月7日（Code Review 三色复审 + robust_parser 首个真技术 5 级 fallback + o2/e2/l2 决策拍板）— 3 commits, +997/-51

> **阶段目标**: 结束自 04-26 起的 11 天空窗——先对 ts-lab 做一次系统复审定方向，再落地第一个**真**技术 `robust_parser`（Tier 1-4 + 29 单测），并把卡了 11 天的 env/SDK/SOP 三项决策正式拍板、连锁动作全部落盘。

本日是 ts-lab 从「只有骨架与 stub」迈向「有真实现」的转折点：上午借 llm-platform session 间隙做的复审把项目漂移与设计真问题盘清（含 `data: Any` 抹平契约、决策瘫痪两条），下午一鼓作气把 robust_parser 从满屏 `NotImplementedError` 写成 308 行可跑的 5 级 fallback，并顺手把三项决策一次过批、重建 `.venv` 跑通全部测试。三次提交按时间顺序为 Code Review（16:46）→ robust_parser（17:11）→ 决策拍板（17:19）。

**Code Review 复审（三色分级，写入 `TODO.md` §Code Review 2026-05-07，+216 行）**
- 在 `TODO.md` 顶部插入完整复审节，结论定调：「设计意图清晰、骨架质量高；但自 04-26 起停滞 11 天，**决策瘫痪是主要瓶颈**」。
- 🟢 **已就绪/应保留**：单一事实源贯彻（`docs/README.md` 跨仓库引用无副本）、Reference Cards RC-1~10 卡片化、`docs/pending-decisions.md` 的「选项+推荐+连锁动作」格式可作决策模板、全 technique `raise NotImplementedError` 符合「显式失败优于隐式兜底」、`eval/metrics.py::iou` + `test_iou_basic` 是唯一真实现+真覆盖选得对。
- 🟡 **漂移/需更新**（表格列出）：TODO 11 天未动、`.venv/` 已存在但 pytest 未装（与 #35「本机无 venv」状态自相矛盾）、`README.md` 「Development Status (2026-04-26)」日期硬编码、`docs/annotation-spec.md` 标 TODO 但实为「框架就绪等 pilot 试标」、`pyproject.toml` 依赖（pandas/numpy/sklearn/matplotlib/…）当前无任何 `.py` 实际 import。
- 🔴 **设计层真问题 A**：`docs/pending-decisions.md` 三项（env/SDK/SOP）连环阻塞 #2/#14-16/#36，11 天没拍 = 在为不存在的他人保留选择权；按工程原则自荐 **o1(uv) + e2(薄壳) + l2(自测+merge)**。
- 🔴 **设计层真问题 B**：8 个 technique 签名统一 `def detect(data: Any, ...)`，`Any` 抹平了「所有 technique 在调用层可互换」这一 harness 核心假设；建议新建 `techniques/types.py` 给出 `TimeSeriesInput` / `AnomalyInterval` TypedDict + `Technique` Protocol（diff 内附完整代码示例）。
- 复用 `../llm-platform/docs/engineering-principles.md` 7 条中适用的 5 条（原则 1 显式失败 / 2 错误出现在现场 / 5 单一事实源 / 6 发布可复现 / 7 运维可验证），并新立 **`fallback by design:` 注释规范**——故意 silent fallback 处必须注明 why，区别于 silent swallow。
- 新增 TODO #40-#44（拍板三项 / 建 types.py / 加 LICENSE / 重审 pyproject 依赖 / README 日期去硬编码）。

**技术路线讨论补遗（同写入 `TODO.md`，避免下次重复讨论已判断过的问题）**
- **稳定性 vs 准确性两轴正交分解**：7 件套不是 7 个独立 trick，而是分打两条独立失败路径——稳定性侧 4 件（robust_parser/guided_json/format_locking/token_budget）治「JSON 不合法/截断/格式漂移」，准确性侧 3 件（self_consistency/self_critique/chain_of_zoom）治「漏检/误检/边界偏」；两轴**必须分开报指标**，否则会出现「看似 F1 涨 3% 实则只是堵住了 truncation」的假胜出。
- **FC ≠ 新技术**辨析（表格精确映射）：Constrained Decoding **≡** `guided_json`（同为 vLLM logits mask）；Function Calling 是**独立第 8 种解法**、与 guided_json 同位（事前约束）；`robust_parser` 是**事后兜底**，与前两者互补不互斥。
- **重要警告**：约束解码保证**格式**容错 0、**不**保证**内容**容错 0（字段值语义、数字真伪、漏检误检都管不了）；异常检测/医疗/金融这类内容必须对的场景仍须配 self_consistency 投票 + self_critique 二审 + 关键场景人工 review。
- **实施顺序微调**：robust_parser 无环境依赖、可立即开工（2-3h）；guided_json 等 ts-platform Issue 1（#36）。**llm-platform 复用边界**：不 import ts-lab 代码、不内嵌 robust_parser/guided_json，网关定位为 Layer A 无状态透传；不把 robust_parser 抽成跨仓库 package（0 LoC 真实现，premature extraction，等 ≥2 个真消费者）。
- 新增 TODO #45（Function Calling 评估，低优先 nice-to-have，作为 vs guided_json 的对照实验留存）。

**robust_parser 实装（首个真 technique，`techniques/vl_self_refinement/robust_parser.py` 5 stub → 308 行，commit d5b931e）**
- 主入口 `parse(raw_output, llm_rewrite_fn=None)` 按序尝试 5 个 tier，先成功者返回；新增 `AnomalyInterval` TypedDict 与 `LlmRewriteFn` 类型别名，明确「robust_parser 本身不持有 LLM client，与 baseline 解耦」。
- **Tier 1** `_tier1_direct`：`json.loads` + `_normalize_to_intervals` 归一化，认 `detected_anomalies`/`anomalies`/`results` 三种 key 变体、裸 list、单对象自动包 list。
- **Tier 2** `_tier2_strip_markdown`：`_MARKDOWN_BLOCK_RE` 剥 ```json ... ``` 包装；散文场景退一步用 `_extract_json_substring` 朴素括号配对，从首个 `{`/`[` 找到匹配的 `}`/`]` 截出 JSON 子串再走 Tier 1。
- **Tier 3** `_tier3_fix_common_errors`：依次清块注释/行注释（`/* */`、`//`）、尾逗号（`_TRAILING_COMMA_RE`）、Python 字面量 `True/False/None`→`true/false/null`，单引号→双引号采**保守策略**（仅当串内无双引号才整体替换，避免破坏内嵌引号），修完链式调用 tier1+tier2。
- **Tier 4** `_tier4_regex_extract`：`_INTERVAL_PAIR_RE` 正则抽所有 `[整数, 整数]` 对，过滤 `end>start`（剔除 `[0,0]` 无意义对），丢失 type/reason 标记为 `"unknown"` + `"regex-extracted, original structure lost"`；约定其「成功」必须抽到 ≥1 对，空 list 视为失败。
- **Tier 5**：`llm_rewrite_fn` 注入框架就绪（带异常捕获、None 时跳过），复用 `_tier1_direct` 解析重写结果——等 baseline runner 提供带 SDK 的 LLM call 后注入真实调用。
- **`ParseFailure` 显式异常**：连一个 `[s,e]` 都抽不出且 Tier 5（若提供）也失败时抛出，携带 `attempted`（尝试过的 tier 列表）+ `raw_output[:200]` + `last_error` 供 debug，落实「显式失败优于隐式兜底」——绝不返回空 list 假装「成功无异常」；每个 tier 降级处均加 `fallback by design:` 注释说明降级原因。

**tier2 散文空 list 误判 bug 修复（开发中暴露并修掉）**
- 现象：散文输入 `"Anomalies at [50, 60]"` 会让 Tier 2 抠出数字 list `[50, 60]`，`_normalize_to_intervals` 归一化为空 list 却被当成「成功」，从而**阻止降级到 Tier 4 正则抽取**、本该抽到的区间丢失。
- 修复：`_normalize_to_intervals` 区分两种空 list 语义——`dict {"detected_anomalies": []}` 是模型说「无异常」、合法返回 `[]`；而**裸 list `[]` 或纯数字 list** 视为「无结构」、`return None` 让上层降级。即裸 list 形态要求至少 1 项可归一化才算成功。

**单元测试（`tests/test_robust_parser.py` 新建 266 行，29 项）**
- 按 tier 分类组织：`TestTier1Direct`（5：标准 schema/裸 list/合法空/非法 JSON→None/alt key）、`TestTier2StripMarkdown`（3：fenced/散文未围栏/干净 JSON 透传不破坏）、`TestTier3FixCommonErrors`（5：尾逗号/单引号/Python 字面量/行注释/三者组合最坏情况）、`TestTier4RegexExtract`（3：散文抽对/跳 `[0,0]`/无对返回空）。
- `TestParseEntry`（10）验证入口选对 tier（clean→1 / markdown→2 / dirty→3 / 散文→4 / 合法空不抛 / 全失败抛 ParseFailure），并用 fake `llm_rewrite_fn` 覆盖 Tier 5 三场景：重写成功、重写仍失败（断言 `attempted` 含 `tier5_llm_rewrite`）、重写函数抛异常被捕获（断言 `last_error` 含异常信息、主流程不被炸飞）。
- `TestNormalize`（4）覆盖归一化边界：list 中部分坏项跳过保留好项不整体失败、单对象自动包 list、`type`/`reason` 缺失填空字符串、unknown 形态返回 None。
- 测试结果 34/34 通过（5 smoke + 29 robust_parser）。

**决策拍板（o2 + e2 + l2，连锁动作落盘，commit c6952e1）**
- **env = o2**：实际采 apt 路线（`python3-pip` + `python3-venv`，**非**复审自荐的 o1/uv），重建 `.venv` 装 pytest + numpy，34 项测试通过；`#2`、`#35` 标完成（当前 venv 最小化，完整 dev 依赖等需要时再 `pip install -e ".[dev]"`）。
- **SDK = e2**（requests 薄壳，避免 premature abstraction）：新建 `clients/__init__.py` + `clients/ts_platform.py`（183 行骨架），含 `_base_url`/`_api_key`/`_auth_headers` + 核心函数 `infer` / `list_data_pool` / `get_series` / `get_results` / `get_raw_model_output` / `health` + `InferResult` TypedDict；全部 `raise NotImplementedError` 保签名稳定但不假实现，`infer()` docstring 内嵌 `requests.post` 实施模板代码；凭据从 `TS_PLATFORM_BASE_URL`/`TS_PLATFORM_API_KEY` 环境变量读、缺失即 RuntimeError。`pyproject.toml` 的 `packages.find` 加 `"clients*"`，`tests/test_smoke.py` 加 `test_imports_clients` 验证 import + 关键函数存在；`#14-16`（ts-platform 正式 SDK 抽取）降优先到 baseline 跑通后，`#39` 完成，新增 `#46` 跟踪薄壳实施。
- **SOP = l2**（自测 + merge 两步）：Sink 段 `#31-#34` 改写，**删除 #32（影子模式 1 周）/ #33（canary 10%）**（单人维护无外部用户，影子/canary 是 ceremony），保留 #31 design doc + PR + feature flag 与 #34 全量切换（flag 保留 1 个月做 fallback 是廉价保险）；`#37` 完成。
- `docs/pending-decisions.md` 顶部状态由「等用户拍板」改为「✅ 已拍板 `o2 + e2 + l2`」，历史段补完整决策记录与理由。
- 测试 35/35 通过（5 smoke + 29 robust_parser，新增 1 个 clients import 烟测）。

### 5月8日（baseline.py 实装 + InferenceFailure 异常衔接 robust_parser + 8 单测 mock 跑通 pipeline）— 1 commit, +254/-10

> **阶段目标**: 落地第二个 technique —— baseline（单次 Qwen-VL 推理、零增强），作为后续所有 technique 的对照基准，并用依赖注入 + fake client 在不依赖真 ts-platform 在跑的前提下跑通整条 pipeline。

继 05-07 robust_parser 之后第二个 technique 落地：把 `baseline.py` 从 `NotImplementedError` 占位实装成可工作的 `detect()`，配 8 个单元测试（提交信息记作「9 单元测试」，按 3 happy + 4 失败 + 1 对照实为 8）全部用注入式 fake client 跑通，42 项测试通过（5 smoke + 29 robust_parser + 8 baseline）。baseline 故意「不」做容错兜底，正是为了之后量化 robust_parser 的真实增益。

**baseline 实装（techniques/vl_self_refinement/baseline.py，+80/-10）**
- 把原占位函数 `detect(data, params)` 重写为正式签名 `detect(series_id, *, client=ts_platform, inference_mode="text", timeout=120) -> list[AnomalyInterval]`，确立「所有 technique 必须遵守」的签名约定（未来由 #41 `techniques/types.py` 形式化）。
- **依赖注入 client**：默认绑定真模块 `clients.ts_platform`，测试时注入 fake 即可跑通整条 pipeline，不需要真 ts-platform 在跑 —— 这是 05-07 SDK=e2 拍板（lab 内 requests 薄壳）后能解耦自测的关键。
- 控制流极简：调一次 `client.infer(series_id, inference_mode=, timeout=)`，按 `result["success"]` 与 `result["detected_anomalies"]` 三分支处理，复用 robust_parser 已定义的 `AnomalyInterval` 类型，不重复造类型。
- **显式失败语义**（呼应 llm-platform engineering-principles.md 原则 1，与 robust_parser 的 `ParseFailure` 同模式）：推理/连接/超时/5xx 失败一律 `raise`，绝不静默返回空 list；而模型说「无异常」返回的空 list 被显式判定为合法。
- 写明设计原则注释：baseline **故意不**用 robust_parser 兜底 —— 容错是 robust_parser technique 的职责，两者必须分开测才能用 RC-8 配对样本 + bootstrap CI 量化 robust_parser 的真实增益。

**InferenceFailure 异常（衔接 robust_parser 对照实验）**
- 新增 `InferenceFailure(Exception)`，构造参数 `error_code` + `message` + `raw_text`，super 消息格式化为 `[{error_code}] {message}`。
- `raw_text` 是核心设计：当 ts-platform 推理成功但 JSON 解析失败时，原始模型输出经异常携带出来，正是 robust_parser technique 的「入口」—— 拿到 raw_text 后再走 5 级 fallback。
- 加入显式契约校验：`success=True` 却 `detected_anomalies is None` 时抛 `CLIENT_CONTRACT_VIOLATION`，把 client 契约违反暴露成显式错误而非空 list。
- `error_message` 缺失时用占位文本 `"inference failed (no message)"`，避免 None 拼接崩溃。

**测试（tests/test_baseline.py，新建 +181）**
- 自建 `FakeClient`：记录每次 `infer` 调用参数 + 返回预设响应，8 个测试全部不依赖真 ts-platform。
- **Happy path（3）**：多区间正常透传 `detected_anomalies`；空 list 合法不抛错（`test_empty_anomalies_is_legitimate`）；校验 `inference_mode="grounding"` + `timeout=60` 正确透传到 `client.infer`。
- **失败路径（4）**：`ERR_TIMEOUT` 抛错并保留 error_code/message；`ERR_PARSE` 时 `raw_text` 原样进入异常供 debug；`error_message` 缺失走占位文本不崩溃；`success=True + detected_anomalies=None` 触发 `CLIENT_CONTRACT_VIOLATION`。
- **对照关系（1）**：`TestBaselineVsRobustParser` 用 doc-test 性质验证 —— 对同一段 markdown 包裹的漂移输出（```` ```json...``` ````），baseline 直接抛 `InferenceFailure`、而 `robust_parser.parse()` 能从同样的 raw_text 救出 `interval=[1,2]`，把「robust_parser 的增益」做成可执行预演（RC-8 paired comparison 的逻辑雏形）。

**文档 / 进度（TODO.md，+2/-1）**
- 将 **#19** baseline.py 从 `[ ]` 勾为 `[x]`，补记实装要点：依赖注入支持 mock、`InferenceFailure` 携 error_code+raw_text、8 单测覆盖 happy/失败/契约违反/vs robust_parser 对照。
- 进度日志追加 2026-05-08 一条：记 baseline.py 实装（依赖注入 + mock 跑通 + 8 单测），并点明 `InferenceFailure` 显式携 raw_text 衔接 robust_parser 对照实验。
- commit 尾注下一步可选项：#20 `run_benchmark.py` CLI + manifest 输出，或 #46 健康检查烟测填实（需 ts-platform 在跑）。

### 6月15日（API 迁移 Phase 1 地基 + inclusive 指标对齐 + 2B 统计检验 + benchmark runner 雏形）— 1 commit, +1637/-255

> **阶段目标**: 把"生产改接远端 OpenAI 兼容 API、不提供 GPU、不用 vLLM"这条新前提落到 ts-lab 侧——夯实类型契约与指标语义地基，并补齐统计检验与 benchmark runner 骨架，让全链路在 mock 下先跑通、真数据/真端点就绪即插即跑。

当天最大一笔提交（20 文件 +1637/-255），一口气把 Phase 1 地基（① API 迁移）、2B 统计检验（②）、benchmark runner 雏形（③）三块同时落地，并配套四份新增/更新文档与五个测试文件；核心代价是 `iou()` 语义从 e-exclusive 翻成 inclusive，已记录方法论文档并标注"已跑 baseline 须重跑"。

**决策与背景（API 迁移拍板）**
- 确立新前提：生产只接入远端 OpenAI 兼容端点、零本地 GPU、不能用 vLLM 加速；ts-lab 端坚持"零 GPU 耦合"（只依赖 `requests`），调整集中在客户端落地 + 技术语义重构 + 模块化，技术函数与后端无关。
- 数据路线拍板：`series_id → 本地 golden dataset 取数 → infer_with_data → normalize_result`（即"本地 loader + with-data"），因 golden 数据在本地、平台真实端点是 `/api/v1/inference/with-data`。
- Track-C 勘误：旧 `docs/track-c/` 部分过时——Issue 1 的"vLLM 原生 guided_json"前提在 API-only 生产失效，改走 provider `response_format`（平台 A1）；真实端点是 `POST /api/v1/inference`，**非** 文档里写的 `/api/v1/inference/external`。

**类型契约（方案 D 地基，techniques/types.py 新增 81 行）**
- 新建 `techniques/types.py`，把原先散落各 technique 的 `data: Any` 收敛成显式 TypedDict + Protocol：`AnomalyInterval` / `TimeSeriesInput` / `InferResult` 三个 TypedDict，`InferClient` / `Technique` 两个 Protocol。
- 核心目的是"技术可移植/可互换"——技术只依赖抽象 `InferClient.infer`，沉淀进平台时只换注入对象、逻辑零重写（方案 D 前提）。
- 在模块 docstring 钉死**区间语义**：`interval = [start, end]` inclusive-inclusive，与 `ts_quality.evaluation.metrics.intervals_to_binary_labels`（`binary[start:end+1]=1`）一致，全 harness（解析/指标/客户端还原）统一此约定。
- `robust_parser.py` 同步改为从 `techniques.types` re-export `AnomalyInterval`（删本地 TypedDict 定义），并加 `__all__` 保持既有 `from ...robust_parser import AnomalyInterval` 调用不变——单一事实源。

**指标对齐 ts_quality（eval/metrics.py +124/-... 行）**
- `iou()` 改 inclusive：分子分母各 `+1`（`inter = min(a1,b1)-max(a0,b0)+1`、`union = max-min+1`）；行为变更 e-exclusive→inclusive，相邻区间 `[0,10]` 与 `[10,20]` 共享端点 10 → 重叠 1 点（IoU≈0.0476 而非 0）。
- `point_f1()` 从 `NotImplementedError` 改为**委托** `ts_quality.evaluation.calculate_combined_metrics`（平台 canonical 指标，保证 benchmark F1 与"+3% F1 沉淀"判据可比）；ts_quality 设为惰性 import 的可选依赖，未装则给出精确 `pip install` 提示。加 `_mv()` 辅助容忍 `'F1 Score'/'F1'` 等命名差异。
- `range_f1()` 实装（Tatbul 2018 简化版）：pred 侧/gt 侧分别按 IoU 阈值判 TP，输出 precision/recall/f1 + `tp_pred`/`fp`/`tp_gt`/`fn` + `mean_iou_tp`；"双方都说无异常"特判为完美 1.0。
- `per_data_type()` 实装：用 `defaultdict` 按 `data_type` 分桶再对每桶套 `metric_fn`，支撑细粒度分层对比。

**2B 统计检验（eval/compare.py +120 行）**
- `paired_bootstrap()` 实装：向量化重采样（`rng.integers` 生成 `(n_iters,n)` 索引含放回），返回观测均值 + percentile CI；空输入/ci 越界显式 `ValueError`（不静默兜底）。
- `mcnemar()` 实装：免 scipy，用 df=1 卡方生存函数 `erfc(sqrt(chi2/2))`，带连续性校正，`b+c==0` 返回 1.0，负计数 `ValueError`。
- `comparison_table()` 实装：按样本下标对齐的等长配对，逐指标算 `delta_mean` + bootstrap CI + `significant`(CI 不含 0)，两表都含 `correct` 键时才算 McNemar；定下 RC-8 验收口径（delta_mean>0 且 CI 不含 0 且 McNemar p<0.05）。

**客户端健壮化 + lab 适配器（ts_lab/clients/ts_platform.py +370、clients/ts_platform.py 重写、loader.py 新增 73 行）**
- `ts_lab/clients/ts_platform.py`：以 vendor 自 ts-quality-evaluator 的生产 `TSPlatformClient` 为底座扩展——`(connect, read)` 分离超时（连接 fast-fail、读超时容大耗时推理）、`submit_with_data`/`poll_result` 异步双段（轮询前 3 次 404 容忍 DB 同步竞态 + 瞬时网络重试 + 超时给可继续查询的提示）、`TSPlatformError` 携 `status_code`/`error_id` + `describe_platform_error()` 错误分类。
- 新增 `_with_method_config()` 把 `response_format`/`inference_mode`/`return_rendered_image` 注入 `options.method_config`（对接平台 A1 透传约定）；`health()`（优先 `/health`，回退带鉴权的 `/inference/methods`）；`normalize_result()` 把平台响应归一化成 ts-lab `InferResult`——`_annotations_to_intervals` 同时支持 index 形与时间戳形 annotations（后者用 timestamps 映射回 index）。
- `clients/ts_platform.py` 从"全 `NotImplementedError` 薄壳"改成真适配器：`infer(series_id)` 走 `_load_series → get_client().infer_with_data → normalize_result`，`get_series`/`list_data_pool`/`health` 实装走本地 golden；`get_raw_model_output`/`get_results` 保留精确挂起说明（依赖平台 A4，baseline 走即时结果不需历史查询）；`InferResult` 改为从 `techniques.types` re-export。
- 新建 `benchmarks/golden_dataset/loader.py`：纯 stdlib（csv/json）加载器，`load_series` 读 `samples/<id>.csv` + `.label.json` → `{series_id, values, timestamps, data_type, ground_truth}`，`list_series` 列全量；数据目录优先级 显式参数 > `TS_LAB_DATASET_DIR` 环境变量 > 默认目录，ground_truth 为 inclusive `[start,end]`。

**benchmark runner 雏形（benchmarks/run_benchmark.py +297 行，方案 D orchestrator 原型）**
- 实装全链路：`_load_technique` 动态 import `techniques.vl_self_refinement.<name>` 取 `detect` → `_load_dataset` 经 loader 取样 → `evaluate_sample` 逐样本调 `detect`（技术异常不中断整轮、记错计 0 分）算 Range-F1@0.5/@0.3 + 委托 point_f1 + 计时 → `aggregate` 总体 + 按 data_type 均值 → `compare` 复用 `eval.compare.comparison_table` 出显著性。
- 报告输出 `write_reports`：CSV（逐样本）+ Markdown（总体表 + data_type 分层表 + failure cases 列表），落到 `eval/reports/<technique>-<dataset>-<timestamp>.{csv,md}`。
- `--mock` 离线冒烟：内置 `_MockClient`（按 series_id 返回预置 `InferResult`）+ `_mock_dataset`（命中/漏报/负样本三例），无平台、无数据即可验证编排。重 import（numpy/ts_quality）全惰性，保证 `import benchmarks.run_benchmark` 轻量、smoke 不破。

**测试（5 个测试文件新增/扩展）**
- 新增 `tests/test_metrics.py`（6 例：iou inclusive 语义、range_f1 完美/双空/FP+FN/阈值效应、point_f1 与 ts_quality 对齐）、`tests/test_compare.py`（14 例：paired_bootstrap 可复现/CI 排零/空/坏 ci，mcnemar 对称/无差/强非对称/连续性/负计数，comparison_table 基本/长度不匹配/空/无 correct 键跳过 McNemar）。
- 新增 `tests/test_loader_and_adapter.py`（6 例：load_series 正常/缺文件、list_series + data_pool、infer 走 index/时间戳两形 annotations、get_raw_model_output 挂起 A4）、`tests/test_run_benchmark.py`（5 例：动态加载 baseline/未知技术、mock 聚合、写报告文件、两 run 相同对比）。
- 扩展 `tests/test_ts_platform_client.py`（+5 例：response_format 注入 method_config、submit_with_data 返回 run_id、poll_result 容忍首个 404 后完成、normalize 时间戳→index、normalize index + raw_text）；`tests/test_smoke.py` 的 `test_iou_basic` 断言改为 inclusive 新值（`6/16`、`1/21`）。

**文档（4 份新增/更新 + 依赖声明）**
- 新建 `docs/api-migration-plan.md`（110 行）：只放 ts-lab 侧行动项（方案 B 客户端落地 / D 模块化 / E 选择性吸收确定性模式，明确不做 LLM 驱动 ReAct），含 §8 实施进度表逐项打勾，背景与平台改动引权威上游单一事实源。
- 新建 `docs/integration-sop.md`（74 行）：定义 mock 联调（CI 默认、无需平台）与 real 联调（连真实平台、`skipif` 门禁）两类流程、7 步 real 联调步骤、错误路径断言、复现要求（manifest 记实际模型名/版本）。
- 更新 `docs/benchmark-methodology.md`：新增"区间语义（inclusive-inclusive，FINAL 2026-06-15）"一节，钉死 point_f1 委托 ts_quality + iou 历史语义变更警告。
- 更新 `README.md`（状态改 "Phase 1 foundation complete"、开发状态表逐项标 ✅、技术优先序改"golden dataset 为关键路径瓶颈/chain_of_zoom 最后做"）、`TODO.md`（追加 3 条 2026-06-15 完成日志）、`pyproject.toml`（加依赖 `ts_quality>=0.6.3`，注明本地 `pip install -e ../../ts_quality`）。

### 6月16日（/simplify 质量清理 7 处 + Track B v1-pilot 50 样本黄金数据集 + n-sigma 统计地板跑通）— 2 commits, +62057/-122

> **阶段目标**: 先把 Phase 1 地基的技术债清干净（行为不变的质量清理），再把卡了全项目的 Track B 黄金数据集从「0 样本骨架」补成 50 条真实生产样本，并用 n-sigma 参考检测器跑通真 runner，证明 loader/runner/metrics 全链路能消费真实数据。

当天分两笔推进：凌晨先做一轮 `/simplify` 质量清理（7 处，py_compile + inline 复现验证行为不变），把 Phase 1 留下的重复与死代码收掉；随后从 `/home/share` 的真实 ZHLH 标注（506 条 / 98 点）+ data100 时序构建出 ts-lab v1-pilot 黄金数据集（50 样本、288 标注区间），并跑出 n-sigma 统计地板报告，给后续真 Qwen-VL baseline 一个下界对照。这是项目从「有骨架、无数据」走到「全链路能跑真实数据」的关键一天。

**质量清理（/simplify，commit 7903f55）**
- `eval/metrics.py` `range_f1`：原先对每对 `(p,g)` 重复算 IoU（tp_pred / tp_gt / matched 三处各算一遍），改为预先一次性算出 `pred_best` / `gt_best`（每条 pred、每条 gt 与对侧的最大 IoU），三处复用，去掉 3× 重算；同时去掉 `matched` 里的 walrus 海象表达式，可读性更好，结果数值不变。
- `ts_lab/clients/ts_platform.py`：抽出私有 `_prepare_data_payload()`（校验 values/timestamps 等长 + 注入 method_config + 组 with-data payload），让 `infer_with_data` 与 `submit_with_data` 共用，消除两处几乎一字不差的 payload 组装重复。
- `ts_lab/clients/ts_platform.py`：`poll_result` 轮询期捕获 `Timeout/ConnectionError` 后原本调了一句 `_ = describe_platform_error(e)` 又丢弃返回值（死代码），直接删掉，只保留 `sleep + continue` 重试，注释补「超过 poll_timeout 才 raise」。
- `ts_lab/clients/ts_platform.py` `_annotations_to_intervals`：删掉从未出现的 `start`/`end` 形态分支，把 annotation 归一收敛为「`interval` index 区间（raw 输出）」+「`start_time`/`end_time` 时间戳区间（平台 annotations）」两种实证形态，docstring 标注真实契约待平台 A1/A3 联调后再固定。
- `techniques/types.py`：`Technique` Protocol 的 `detect` 签名从旧的 `detect(data, params=None)` 对齐到 baseline 的真实签名 `detect(series_id, *, client, inference_mode="text", timeout=120, **params)`，明确「series_id-first + 依赖注入 client、取数由 client 负责、技术特有参数走 `**params`」，让占位技术按统一契约实现。
- `benchmarks/run_benchmark.py`：`aggregate` 把「整体聚合」与「按 data_type 聚合」抽成内嵌 `_agg(rows)` 复用，去掉两段重复的字段均值循环；并给 `_mean` 补 docstring（跳过非数值如 ts_quality 未装时 point_f1 为 None，无数值返回 None）。

**测试收敛（commit 7903f55）**
- 新建 `tests/conftest.py`，把散落在两个测试文件里的 fake HTTP 替身统一为 `FakeResponse`（最小 requests.Response 替身）+ `FakeSession`（按序返回预置响应、记录每次 `(verb, url, body)` 调用）。
- `tests/test_loader_and_adapter.py` 删掉本地 `_R`/`_S` 两个 fake 类，改 `from conftest import FakeResponse, FakeSession`，调用点 `_S(...)`/`_R(...)` 全替换。
- `tests/test_ts_platform_client.py` 同样删掉本地 `_FakeResp`/`_FakeSession`，统一引 conftest 版本（response_format 透传 / submit_with_data 返回 run_id / poll 容忍初始 404 等用例全部复用收敛后的 fakes）。

**数据集构建（Track B v1-pilot，commit 5b78284）**
- 新增 `benchmarks/scripts/build_golden.py`（231 行，仅 stdlib + numpy，无 pandas）：从标注 JSON（506 条 / 98 点，start/end 为墙钟 ISO datetime）+ data100 逐点 CSV（~15M 行、1s 采样）构建样本。
- 核心算法：per-point 全段 M4(min/max 保形) 降采样到 ~1200 点（`m4_indices` 保留首尾 + 每桶 nanargmin/nanargmax 极值），对原始 CSV 做两遍流式扫描（第一遍 `_read_values` 只读 value 列省内存、第二遍 `_read_times_at` 取选中行时间戳）。
- 标注映射：`_to_index_interval` 用 `searchsorted` 把标注墙钟 `[t0,t1]` 落到降采样轴上的整数 index 区间 `[start,end]`（inclusive，对齐 ts_quality / techniques.types；零时长标注→单点，clamp 到 `[0,n-1]`）。
- 抽样策略：`build` 用 seed=42 抽 50 点，但先把含稀有类型「数据中断」的点 `rare` 提到前面优先纳入，再 shuffle 其余，保证稀有类型不被随机丢掉。
- 落盘 50 套 `samples/<point>.{csv,label.json}`：CSV 为 `timestamp,value`；label.json 含 `data_type`（`_infer_data_type` 波形启发式 step/noisy/constant/continuous）/ `source`（`iotdb:...#point`）/ `annotators` / `intervals`。最终分布 data_type=step30 / noisy12 / continuous8（无 constant），label_kind=异常154 / 跳变132 / 数据中断2，共 288 区间。

**管道验证 / n-sigma 统计地板（commit 5b78284）**
- 用 n-sigma（3σ）参考检测器经真实 `run_benchmark` runner 跑通全 50 样本（无需平台 / Qwen），产出 `eval/reports/nsigma-ref-v1-pilot-20260616.{md,csv}`。
- 整体地板：Range-F1@0.5=0.0424 / @0.3=0.1183 / Precision 0.0484 / Recall 0.0410 / Mean IoU(TP)=0.0743，失败样本 0、延迟 ~2ms。
- 按 data_type 分层：continuous 0.125 / noisy 0.0 / step F1@0.3=0.1638（F1@0.5=0.0374）。
- 意义：朴素离群检测几乎抓不到人工标注的上下文异常 / 振荡 → 这是性能下限（floor），真 Qwen-VL baseline 应显著超过它；同时证明数据集能被 loader/runner/metrics 完整消费、per-data_type 分层报告可用。

**文档与审计（commit 5b78284）**
- 改写 `benchmarks/golden_dataset/manifest.json`：从「samples=0 骨架」填实为 samples=50、source=`iotdb:root.zhlh_202307_202412.ZHLH_4C_1216`、n_out_m4=1200、distribution（data_type + label_kind + negative_samples=0）、annotators、`kappa_score=null` 并加 `kappa_note`（实质单标注人：标注组长 501/506、system 5/506、点级零重叠 → kappa 不可算）、`leakage_risk=low`。
- 新增 `benchmarks/golden_dataset/audit/data-audit-2026-06-16.md`：按 RC-1 七问记录来源（标注 506/98 + data100 时序）、时间范围（标注 2023-07-17~2024-11-06，时序完整覆盖）、泄漏风险 low、异常定义（异常/跳变/数据中断，非简单离群点），并显式列出三处缺口——无负样本（98 点皆有标注 → FP 率本轮不可测）、时间分辨率粗（467 天/1200≈9.4h/点）、data_type 为启发式非人工核定；附可复现命令与「真 baseline 待 ts-platform 在线（注册自建端点 provider + `pip install -e ../../ts_quality`）」的下一步。

**TODO / 进度记录（两笔 commit）**
- `TODO.md` 三轨状态刷新：Track A 标「Phase 1 完成（2026-06-15, cddf7a0）」，Track B 由「未开始」→后续「v1-pilot 已建」，并新增「§下一步与待决（2026-06-16）」记 3 个待拍板决策（数据来源 / 第二标注人 kappa / baseline 联调后端）+ 推进顺序建议。
- 补「完成日志」两条：2026-06-16 的 /simplify 质量清理 7 处（py_compile + inline 复现验证、当时停在工作区待提交），以及 Track B v1-pilot 黄金数据集已建。
- 备注：5b78284 共 +61926 行 insertion 几乎全部是 50 套样本 CSV / label.json 数据文件（每个 CSV ~1200 行），真正的逻辑改动只集中在 `build_golden.py` + manifest + audit + nsigma 报告 + TODO。

---

## 4. 周报（按自然周汇总）

### Week 1（2026-04-20 ~ 2026-04-26）— Day1 三轨开张：从零立住 harness 定位

**主题**: 单日把三轨仓库骨架、7 件套技术占位、eval/benchmarks 框架与文档体系一次性搭齐，再据 ts-platform 真实代码把计划校准到「单人维护」现实。

**关键产出**:
- `git init` 落地 43 文件 / 2054 行完整骨架；技术模块全 `NotImplementedError`，仅 `iou()` 与 `ANOMALY_SCHEMA` 真正实装。
- 立住 README 使命与「**harness 不是 agent**」定位；`TODO.md`（333 行）成单一事实源，含 RC-1~RC-10 十张决策卡片 + #1-#34 任务清单。
- 一次建齐执行类文档（golden-dataset / annotation-spec / benchmark-methodology / reproducibility）+ Track C 三份 issue 5 段式 spec 草稿。
- 5 个冒烟测试（import 健全性 + iou + ANOMALY_SCHEMA 结构）。
- 当天复审 ts-platform 真实代码，发现「同一人维护两仓库」「`vllm_client.py:303` 已 graceful 返回 raw_text」等颠覆性事实，据此把 Track C 从「提 issue 等合并」改为「直接实装」、Issue 3 紧迫性降级。

**决策与方向**: 确立 harness-not-agent 定位；Track C 改单人维护视角（删 issue tracker 流程）；ts-lab 已推 github.com/dff652/ts-lab；列出 env/SDK/SOP/j 四个待用户拍板问题但当天未拍。

**遗留**: env/SDK/SOP 三项决策悬而未决（直接阻塞 pytest #2、SDK 抽取、沉淀 SOP）；本机无 pip/venv/conda，pytest 卡环境；技术全是 stub。

### Week 2（2026-05-04 ~ 2026-05-10）— 决策破冰：环境/客户端/首两个真技术连发

**主题**: 结束自 04-26 起的 11 天空窗，从「决策瘫痪」破冰——三项卡脖子决策一次过批，并连续落地第一个（robust_parser）与第二个（baseline）真技术。

**关键产出**:
- 05-06 把 env/SDK/SOP 剥离成 `docs/pending-decisions.md`（选项+推荐+连锁动作可一次过批），并按 o2 重建 `.venv`、按 e2 落地 `ts_lab.clients.TSPlatformClient` 薄壳 + 4 单测。
- 05-07 三色 Code Review 把项目漂移与设计真问题（`data: Any` 抹平契约、决策瘫痪）盘清；同日落地 robust_parser（5 stub → 308 行 Tier1-4 五级 fallback + `ParseFailure` 显式异常 + 29 单测），并修掉 tier2 散文空 list 误判 bug。
- 05-07 三项决策正式拍板 `o2 + e2 + l2`，连锁动作全部落盘（建 clients 包、删 #32 影子/#33 canary）。
- 05-08 落地 baseline（83 行单次推理 + `InferenceFailure` 携 raw_text 衔接 robust_parser + 8 单测 mock 跑通），当时 42 项测试通过（其后随 API 迁移增至 83）。
- 明确两轴正交分解（稳定性 4 + 准确性 3 必须分开报指标）、FC≠新技术辨析、llm-platform 复用边界。

**决策与方向**: env=o2（apt 装 venv/pip，非自荐 o1）· SDK=e2（requests 薄壳，避免 premature abstraction）· SOP=l2（自测+merge 两步）；baseline 故意不用 robust_parser 兜底，以便日后用 RC-8 配对 + bootstrap 量化真实增益。

**遗留**: 6 个技术仍 stub；guided_json 等 Track C Issue 1；健康检查烟测需 ts-platform 在跑才能填实；黄金数据集仍 0 样本。

### Week 3（2026-06-15 ~ 2026-06-21）— API 迁移 Phase 1 地基 + v1-pilot 数据集 + 全链路跑通

**主题**: 把「生产改远端 API、不提供 GPU、不用 vLLM」新前提落到 ts-lab 侧，夯实 Phase 1 地基；并把卡了全项目的 Track B 数据集从 0 样本补成 50 条真实样本，用 n-sigma floor 跑通全链路。

**关键产出**:
- 06-15 一笔大提交（20 文件 +1637/-255）同时落地：`techniques/types.py` 类型契约（3 TypedDict + 2 Protocol，钉死 inclusive 区间语义）、`eval/metrics.py`（iou 改 inclusive + point_f1 委托 ts_quality + range_f1/per_data_type 实装）、`eval/compare.py` 2B 统计检验（paired_bootstrap/mcnemar/comparison_table）、客户端健壮化 + lab 适配器 + loader、`run_benchmark.py` 全链路雏形（+--mock 离线冒烟），配 5 个测试文件与 4 份文档。
- 06-16 凌晨 /simplify 质量清理 7 处（行为不变，py_compile + inline 验证）+ 测试 fake 收敛到 `conftest.py`。
- 06-16 用 `build_golden.py`（231 行）从真实 ZHLH 标注（506/98）+ data100 构建 v1-pilot 50 样本（288 区间，M4 降采样 ~1200 点 + searchsorted 标注映射）。
- n-sigma 参考地板经真 runner 跑通全 50 样本：Range-F1@0.5=0.0424 / @0.3=0.1183，证明 loader/runner/metrics/compare 全链路消费真实数据 OK，给真 baseline 一个统计下界对照。
- 数据审计 + manifest 填实，显式记录三处缺口（无负样本 / kappa 不可算 / data_type 启发式）。

**决策与方向**: 生产改远端 OpenAI 兼容 API / 零 GPU / 不用 vLLM；数据路线 = 本地 loader + with-data；Track-C 勘误（Issue 1 改走 provider `response_format`、真实端点修正）；区间语义 FINAL inclusive-inclusive；iou 语义变更已记录、已跑 baseline 须重跑。

**遗留**: 真 Qwen-VL baseline 待 ts-platform 联调（注册自建端点 + `pip install -e ../../ts_quality`）；负样本缺口（FP 率不可测）；6 个技术仍 stub；Track C 三项 spec ready 待实装。

### 关于两段长空窗的说明

- **2026-04-27 ~ 2026-05-03（约 1 周）— 决策瘫痪期**: env/SDK/SOP 三项决策迟迟未拍，直接阻塞 pytest、SDK 抽取与首个技术开工；05-07 Code Review 把这段定调为「**决策瘫痪是主要瓶颈**——在为不存在的他人保留选择权」。同期维护者主战场在 ts-platform / llm-platform，ts-lab 是间隙推进。
- **2026-05-11 ~ 2026-06-14（约 5 周）— 主战场占用窗口**: ts-lab 无新提交。维护者（与 ts-platform 同一人）在此期间集中精力于 ts-platform 的生产升级、昇腾/异构适配、推理引擎容器化等主线（参见 ts-platform 同期日志），ts-lab 作为独立外部 R&D harness 在间隙推进，至 06-15 因「生产改远端 API」新前提确立才重启。

---

## 5. 当前状态与下一步

### 三轨状态

| Track | 状态 | 关键缺口 |
|------|------|---------|
| A 工程 | **Phase 1 地基完成** | types/metrics/client/loader/baseline/robust_parser(Tier1-4)/compare/runner 全部落地；SDK 路线=e2（lab 内 requests 薄壳，正式 SDK 延后）。缺口：6 个技术仍 stub、真 Qwen-VL baseline 未联调 |
| B 数据 | **v1-pilot 50 样本已落地** | 真实 ZHLH 生产数据（源 `iotdb:root.zhlh_202307_202412.ZHLH_4C_1216`），分布 step30/noisy12/continuous8（无 constant）、label_kind 异常154/跳变132/数据中断2、288 区间，泄露风险 low。缺口：**负样本 0**（FP 率本轮不可测）、**kappa=null**（单标注人，质量门不可算） |
| C 平台 | **spec 完成，直接实装待启动** | Issue1 `response_format` 透传 / Issue2 渲染图回传 / Issue3 `raw_model_output` 落库 三项 spec ready；单人维护无需提 issue，直接在 ts-platform 实装即可 |

### 关键路径 / 瓶颈

- **真 Qwen-VL baseline 待平台联调**: 当前里程碑仅为 n-sigma 统计地板（非真模型），真 baseline 需 ts-platform 在线 + 注册自建端点 provider + `pip install -e ../../ts_quality`，才能对照 floor 验证「真模型应显著超过 0.0424/0.1183」。
- **负样本缺口**: v1-pilot 98 点皆有标注、负样本 0，FP 率本轮不可测，需补 5-10 条无异常序列。
- **Issue 1 解锁 guided_json**: 稳定性侧第二个技术 guided_json 依赖 Track C Issue 1（`response_format` → provider 透传），未实装前无法开工。

### 下一步建议顺序

1. **注册自建端点跑真 baseline**: ts-platform 注册远端 OpenAI 兼容 provider + `pip install -e ../../ts_quality`，让 baseline 走真 Qwen-VL 跑通 v1-pilot。
2. **对照 n-sigma floor**: 用真 baseline 结果对照统计地板（@0.5=0.0424 / @0.3=0.1183），确认真模型显著超过下界并定基线。
3. **实装稳定性侧技术**: 先 Track C Issue 1 解锁 guided_json，再依次 self_consistency / self_critique 等（chain_of_zoom 依赖 Issue 2、最复杂最后做）。
4. **组合消融**: 按 RC-8 验收口径（delta_mean>0 且 bootstrap CI 不含 0 且 McNemar p<0.05）做配对对照与组合消融，稳定性/准确性两轴分开报指标。
5. **沉淀回 ts-platform**: 技术验证达标（≥+3% F1, p<0.05）后，以平台 registry method + adapter 形式沉淀进 ts-platform。

并行补缺：补 5-10 条负样本入 v1-pilot（解锁 FP 率）；若引入第二标注人则补 kappa 质量门。

---

## 6. 日报 / 周报维护约定

本文件是 ts-lab 的**叙事性开发工作日志**，随项目推进持续追加，约定如下：

- **§3 每日工作详情**: 每个活跃日（有提交）追加一个 `### M月D日（主题）— K commits, +X/-Y` 小节，正文先一句 `> **阶段目标**`，再按提交/主题分组写 bullet。无提交日不写条目（日历里标 `*(休息)*` / `*(无提交)*` / `*(空窗)*`）。
- **§4 周报**: 每过完一个自然周（或一段活跃窗口）追加一个 `### Week N（起~止）— 主题` 小节，把该周活跃日归并成「主题 / 关键产出（3-5 条）/ 决策与方向 / 遗留」四段；长空窗在「关于空窗的说明」里如实交代原因（决策瘫痪 / 主战场占用等）。
- **§2 开发日历**: 新活跃日补对应月份表格的单元格（`**D**<br>主题1<br>主题2` 写法，日期须对齐真实星期）；跨月时新建该月 Mon~Sun 表。
- **§1 项目整体进度**: 里程碑/规模数字（提交数、LOC、测试函数数、文档数、三轨状态、当前里程碑）按 HEAD 实况刷新；模块表随组件状态翻篇。

**与 `TODO.md` 的分工**: `TODO.md` 是**任务状态流转的单一事实源**（#编号任务清单、决策卡片 RC-*、待决问题、「完成日志」记某任务何时勾掉）；本报告记**叙事性工作日志**（某天做了什么、为什么、踩了什么坑、连带影响）。两者互补——TODO 回答「还有什么没做 / 某任务什么状态」，本报告回答「这段时间项目怎么走过来的」。新增完成项时：先在 `TODO.md` 勾掉任务 + 追「完成日志」一行，再到本报告 §3 追当天叙事条目。

**日报条目模板**:

```
### M月D日（主题）— K commits, +X/-Y

> **阶段目标**: 一句话说清当天要把什么从 A 推到 B。

**分组标题 1（commit 短哈希 / 文件，+a/-b）**
- 做了什么、为什么这么做、关键设计决策。
- 踩到的坑 + 修复。

**测试**
- 新增/扩展了哪些测试，覆盖什么，最终 N/N 通过。

**文档 / 进度（TODO.md）**
- 勾掉哪些 #任务、追了哪条完成日志、留了什么下一步。
```

**周报条目模板**:

```
### Week N（YYYY-MM-DD ~ YYYY-MM-DD）— 主题

**主题**: 本周一句话总览。

**关键产出**:
- 3-5 条本周最重要的落地物（带数字：LOC / 测试数 / 提交数）。

**决策与方向**: 本周拍板了什么、定了什么方向。

**遗留**: 留到下周的缺口 / 阻塞 / 待决项。
```
