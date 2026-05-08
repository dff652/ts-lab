"""Baseline: single-pass Qwen-VL inference, no enhancement.

See ts-platform/docs/design-vl-self-refinement.md §3.0.

定义：
  baseline = 调一次 ts-platform 推理 API，要么拿到结构化结果，要么显式失败。
  **不**做 robust_parser 兜底（那是 robust_parser technique 的职责，要分开
  对比才能量化 robust_parser 的增益）。

签名约定（所有 technique 必须遵守，未来由 #41 techniques/types.py 形式化）：
  detect(series_id: str, *, client=ts_platform, **params) -> list[AnomalyInterval]

依赖注入:
  client 默认是 clients.ts_platform 模块；测试时注入 fake client 即可
  跑通整条 pipeline，不需要真 ts-platform 在跑。

失败语义（呼应工程原则 1：显式失败优于隐式兜底）：
  - 推理成功 + 解析成功 → 返回区间 list（可能为空，模型说"无异常"是合法）
  - 推理成功 + 解析失败 → 返回 InferResult["raw_text"] 不在 baseline 处理；
                        baseline raise InferenceFailure
  - 推理失败（连接 / 超时 / 5xx） → raise InferenceFailure
"""
from __future__ import annotations

from typing import Any

from clients import ts_platform
from techniques.vl_self_refinement.robust_parser import AnomalyInterval


class InferenceFailure(Exception):
    """推理或解析失败。包含错误码和原始 raw_text 便于 debug + 后续 robust_parser 对照。"""

    def __init__(self, error_code: str | None, message: str, raw_text: str | None = None):
        self.error_code = error_code
        self.raw_text = raw_text
        super().__init__(f"[{error_code or 'UNKNOWN'}] {message}")


def detect(
    series_id: str,
    *,
    client: Any = ts_platform,
    inference_mode: str = "text",
    timeout: int = 120,
) -> list[AnomalyInterval]:
    """单次 Qwen-VL 推理，返回区间 list。

    Args:
        series_id: ts-platform data_pool 序列 ID。
        client: ts-platform 客户端模块（默认真 client；测试注入 fake）。
        inference_mode: "text" | "grounding"。
        timeout: 推理超时（秒）。

    Returns:
        AnomalyInterval list（可能为空）。

    Raises:
        InferenceFailure: 推理 API 失败或返回 success=False。
    """
    result = client.infer(
        series_id,
        inference_mode=inference_mode,
        timeout=timeout,
    )

    if not result.get("success"):
        raise InferenceFailure(
            error_code=result.get("error_code"),
            message=result.get("error_message") or "inference failed (no message)",
            raw_text=result.get("raw_text"),
        )

    anomalies = result.get("detected_anomalies")
    if anomalies is None:
        # success=True 但 detected_anomalies 是 None（不应发生，client contract 违反）
        raise InferenceFailure(
            error_code="CLIENT_CONTRACT_VIOLATION",
            message="client returned success=True but detected_anomalies is None",
            raw_text=result.get("raw_text"),
        )

    return list(anomalies)
