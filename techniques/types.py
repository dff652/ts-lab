"""ts-lab 技术层共享类型契约（TODO #41）。

把原先散落各 technique 的 `data: Any` 收敛成显式 TypedDict + Protocol，
让技术「可移植 / 可互换」：技术只依赖抽象 `InferClient.infer`，沉淀进平台时
只换注入对象、逻辑零重写（见 docs/api-migration-plan.md 方案 D）。

**区间语义**：`interval = [start, end]` **inclusive-inclusive**，与官方算法包
ts_quality 一致（`ts_quality.evaluation.metrics.intervals_to_binary_labels`
用 `binary[start:end+1] = 1`）。全 harness（解析 / 指标 / 客户端还原）统一此约定，
保证 benchmark F1 与平台 canonical 指标可比（见 docs/benchmark-methodology.md）。
"""
from __future__ import annotations

from typing import Literal, Protocol, TypedDict

# [start, end]，两端均含（inclusive-inclusive）。
Interval = tuple[int, int]

InferenceMode = Literal["text", "grounding"]
DataType = Literal["step", "noisy", "constant", "continuous"]


class AnomalyInterval(TypedDict):
    """单个异常区间。interval=[start, end] inclusive-inclusive。"""

    interval: list[int]
    type: str
    reason: str


class TimeSeriesInput(TypedDict, total=False):
    """技术 detect() 的标准输入。total=False：部分字段可缺省。"""

    series_id: str
    values: list[float]
    timestamps: list[str]          # ISO 8601，可选
    data_type: DataType
    inference_mode: InferenceMode


class InferResult(TypedDict, total=False):
    """ts-platform 单次推理的归一化结果（client.infer 的返回契约）。

    detected_anomalies：解析后 index 区间（inclusive）；失败时 None。
    raw_text：原始 VL 输出（依赖平台 A4 raw_model_output 暴露；缺则 None）。
    """

    success: bool
    detected_anomalies: list[AnomalyInterval] | None
    raw_text: str | None
    error_code: str | None
    error_message: str | None
    latency_ms: int | None


class InferClient(Protocol):
    """技术依赖的最小推理客户端契约（依赖注入用）。

    lab 注入 REST 客户端；平台沉淀时注入直接调 call_external_qwen_api 的薄封装。
    两端实现同一 Protocol → 技术逻辑零重写。
    """

    def infer(
        self,
        series_id: str,
        *,
        inference_mode: InferenceMode = "text",
        response_format: dict | None = None,
        return_rendered_image: bool = False,
        timeout: int = 120,
    ) -> InferResult: ...


class Technique(Protocol):
    """推理时增强技术的统一签名契约（描述 baseline.detect 的真实签名）。

    技术是 series_id-first + 依赖注入 `client` 的可调用；取数由 client 负责。
    技术特有参数走 `**params`（如 self_consistency 的 n_samples）。
    """

    def detect(
        self,
        series_id: str,
        *,
        client: InferClient = ...,
        inference_mode: InferenceMode = "text",
        timeout: int = 120,
        **params: object,
    ) -> list[AnomalyInterval]: ...
