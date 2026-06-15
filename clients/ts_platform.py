"""ts-lab 侧推理适配器（lab adapter，e2 路线）。

把 baseline / technique 用的 `infer(series_id, ...)` 契约，桥接到平台 inline 推理：
  series_id → 本地 golden dataset 取数 → TSPlatformClient.infer_with_data
            → normalize_result → InferResult

数据路线（2026-06-15 拍板）：**本地 loader + with-data**（golden dataset 在本地；平台真实
端点是 /api/v1/inference/with-data）。详见 docs/api-migration-plan.md §B1 + docs/integration-sop.md。

凭据从环境变量读：
  TS_PLATFORM_BASE_URL（默认 http://localhost:8100）+ TS_PLATFORM_API_KEY（缺失即 RuntimeError）。

工程原则：失败显式 raise（不静默兜底）；未就绪能力（依赖平台 A4）给精确 NotImplementedError。
"""
from __future__ import annotations

import os
from typing import Any

# 单一事实源：InferResult 类型定义在 techniques.types（此处 re-export 兼容旧引用）。
from techniques.types import InferResult  # noqa: F401
from ts_lab.clients.ts_platform import TSPlatformClient

DEFAULT_BASE_URL = "http://localhost:8100"  # ts-platform dev 端口（与 evaluator / SOP 一致）
DEFAULT_TIMEOUT = 120
DEFAULT_METHOD = "qwen"

_client: TSPlatformClient | None = None


def _base_url() -> str:
    return os.environ.get("TS_PLATFORM_BASE_URL", DEFAULT_BASE_URL)


def _api_key() -> str:
    """从环境变量读 API key。缺失即 RuntimeError（不给默认值，遵循工程原则 1）。"""
    key = os.environ.get("TS_PLATFORM_API_KEY")
    if not key:
        raise RuntimeError(
            "TS_PLATFORM_API_KEY environment variable not set. "
            "Set it to a valid ts-platform API key before calling client functions."
        )
    return key


def get_client() -> TSPlatformClient:
    """惰性构造并复用 TSPlatformClient（凭据从环境变量取）。"""
    global _client
    if _client is None:
        _client = TSPlatformClient(_base_url(), api_key=_api_key(), timeout=600)
    return _client


def _load_series(series_id: str) -> dict[str, Any]:
    from benchmarks.golden_dataset.loader import load_series  # 惰性，避免 import 期耦合
    return load_series(series_id)


# ---------------------------------------------------------------------------
# 推理（核心）—— baseline / technique 的依赖注入入口
# ---------------------------------------------------------------------------

def infer(
    series_id: str,
    *,
    inference_mode: str = "text",
    response_format: dict | None = None,
    return_rendered_image: bool = False,
    timeout: int = DEFAULT_TIMEOUT,
    client: Any = None,
    loader: Any = None,
) -> InferResult:
    """对单条本地序列触发平台 Qwen-VL 推理，返回归一化 InferResult。

    Args:
        series_id: 本地 golden dataset 序列 ID。
        inference_mode: "text" | "grounding"。
        response_format: 结构化输出 schema（透传到 options.method_config；依赖平台 A1）。
        return_rendered_image: 是否回传渲染图（依赖平台 A2/Issue 2）。
        timeout: 异步轮询最大等待（秒）。
        client / loader: 可注入（测试用；默认环境客户端 + golden loader）。

    Returns:
        InferResult（success/detected_anomalies(index 区间)/raw_text/error_*/latency_ms）。
    """
    series = (loader or _load_series)(series_id)
    cli = client or get_client()
    resp = cli.infer_with_data(
        method=DEFAULT_METHOD,
        point_name=series_id,
        values=series["values"],
        timestamps=series["timestamps"],
        response_format=response_format,
        inference_mode=inference_mode,
        async_mode=True,
        poll_timeout=timeout,
    )
    return cli.normalize_result(resp, point_name=series_id, timestamps=series["timestamps"])


# ---------------------------------------------------------------------------
# 数据池（本地 golden dataset）
# ---------------------------------------------------------------------------

def list_data_pool(page: int = 1, page_size: int = 50, *, data_type: str | None = None) -> dict[str, Any]:
    """列本地 golden dataset 序列（lab data pool）。返回 {"items": [...], "total": int}。"""
    from benchmarks.golden_dataset.loader import list_series
    ids = list_series()
    start = (page - 1) * page_size
    return {"items": ids[start:start + page_size], "total": len(ids)}


def get_series(series_id: str) -> dict[str, Any]:
    """本地 golden 序列详情（values/timestamps/data_type/ground_truth）。"""
    return _load_series(series_id)


# ---------------------------------------------------------------------------
# 结果 / 原始输出
# ---------------------------------------------------------------------------

def get_results(series_id: str | None = None, *, page: int = 1, page_size: int = 50) -> dict[str, Any]:
    raise NotImplementedError(
        "Pending: 平台 results 查询端点接入。baseline 走 infer() 即时结果，暂不需要历史查询。"
    )


def get_raw_model_output(result_id: int) -> str | None:
    raise NotImplementedError(
        "Pending: 依赖平台 A4（raw_model_output 落库 + API 暴露）。就绪后 infer() 的 "
        "InferResult['raw_text'] 即含原始输出，无需单独查询。"
    )


# ---------------------------------------------------------------------------
# 健康检查
# ---------------------------------------------------------------------------

def health() -> dict[str, Any]:
    """ts-platform 连通性烟测（环境就绪后第一个该跑的函数）。"""
    return get_client().health()
