"""异常检测指标：Range-based F1、Point-level F1、IoU。

**区间语义**：`[start, end]` **inclusive-inclusive**（两端均含），与官方算法包
ts_quality 一致（`intervals_to_binary_labels` 用 `binary[start:end+1]=1`）。
相邻区间 `[0,10]` 与 `[10,20]` 共享端点 10 → 重叠 1 点（非 0）。

权威定义见 `docs/benchmark-methodology.md`；改这里的语义必须同步该文档并重跑 baseline。

分工：
- Point-level F1 委托 `ts_quality.evaluation.calculate_combined_metrics`（平台 canonical
  指标，保证 benchmark F1 与平台 /「+3% F1 沉淀」判据可比）。ts_quality 为可选依赖，
  仅 `point_f1()` 调用时惰性 import；未装则给出明确安装提示。
- Range-based F1（Tatbul 2018，IoU 阈值匹配）ts_quality 无对应，本地实现，基于已对齐的
  inclusive `iou()`。
"""
from __future__ import annotations

from collections import defaultdict
from typing import Callable, Sequence

Interval = tuple[int, int]


def iou(a: Interval, b: Interval) -> float:
    """两个 `[start, end]` 区间的 IoU，**inclusive-inclusive**。

    >>> round(iou((0, 10), (5, 15)), 4)
    0.375
    >>> iou((0, 10), (0, 10))
    1.0
    >>> iou((0, 10), (20, 30))
    0.0
    >>> round(iou((0, 10), (10, 20)), 4)   # 共享端点 10
    0.0476
    """
    inter = max(0, min(a[1], b[1]) - max(a[0], b[0]) + 1)
    union = max(a[1], b[1]) - min(a[0], b[0]) + 1
    return inter / union if union > 0 else 0.0


def _mv(m: dict, *keys: str):
    """从 ts_quality 指标 dict 里按候选 key 取值（容忍 'F1 Score'/'F1' 命名差异）。"""
    for k in keys:
        if k in m:
            return m[k]
    raise KeyError(f"none of {keys} in metrics dict (keys={list(m)[:8]}...)")


def point_f1(
    pred: Sequence[Interval],
    gt: Sequence[Interval],
    length: int,
) -> dict:
    """Point-level precision / recall / F1（委托 ts_quality，平台 canonical 语义）。

    Returns: {"precision","recall","f1","tp","fp","fn","tn"}。
    """
    try:
        from ts_quality.evaluation import calculate_combined_metrics
    except ImportError as e:  # 明确失败优于隐式兜底
        raise ImportError(
            "point_f1 依赖官方算法包 ts_quality（平台 canonical 指标）。请安装："
            "pip install -e /home/ym/ilabel/dff/ts_quality  或  pip install 'ts_quality>=0.6.3'"
        ) from e

    m = calculate_combined_metrics(
        true_intervals=[list(g) for g in gt],
        detected_intervals=[list(p) for p in pred],
        timeseries_length=length,
    )
    return {
        "precision": _mv(m, "Precision", "precision"),
        "recall": _mv(m, "Recall", "recall"),
        "f1": _mv(m, "F1 Score", "F1", "f1"),
        "tp": _mv(m, "TP"),
        "fp": _mv(m, "FP"),
        "fn": _mv(m, "FN"),
        "tn": _mv(m, "TN"),
    }


def range_f1(
    pred: Sequence[Interval],
    gt: Sequence[Interval],
    iou_threshold: float = 0.5,
) -> dict:
    """Range-based F1（Tatbul 2018 简化版），基于 inclusive `iou()`。

    - 预测 `p` 计 TP：存在某 gt `g` 使 `iou(p,g) >= 阈值`，否则 FP。
    - gt `g` 计 TP：存在某预测 `p` 使 `iou(p,g) >= 阈值`，否则 FN。
    - precision = pred 侧 TP / |pred|；recall = gt 侧 TP / |gt|。
    - mean_iou_tp：匹配上的预测区间（取与 gt 的最大 IoU）的均值。

    Returns: {"precision","recall","f1","tp_pred","fp","tp_gt","fn","mean_iou_tp"}。
    """
    pred = list(pred)
    gt = list(gt)

    if not pred and not gt:  # 都说"无异常" → 完美
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0,
                "tp_pred": 0, "fp": 0, "tp_gt": 0, "fn": 0, "mean_iou_tp": 0.0}

    # 每条 pred / gt 与对侧的最大 IoU，各算一次（避免对每对 (p,g) 重复计算 IoU）
    pred_best = [max((iou(p, g) for g in gt), default=0.0) for p in pred]
    gt_best = [max((iou(p, g) for p in pred), default=0.0) for g in gt]

    tp_pred = sum(1 for v in pred_best if v >= iou_threshold)
    fp = len(pred) - tp_pred
    tp_gt = sum(1 for v in gt_best if v >= iou_threshold)
    fn = len(gt) - tp_gt

    precision = tp_pred / len(pred) if pred else 0.0
    recall = tp_gt / len(gt) if gt else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    matched = [v for v in pred_best if v >= iou_threshold]
    mean_iou_tp = sum(matched) / len(matched) if matched else 0.0

    return {"precision": precision, "recall": recall, "f1": f1,
            "tp_pred": tp_pred, "fp": fp, "tp_gt": tp_gt, "fn": fn,
            "mean_iou_tp": mean_iou_tp}


def per_data_type(
    results: list[dict],
    metric_fn: Callable[[list[dict]], dict],
) -> dict[str, dict]:
    """按 `data_type` 分层聚合指标（细粒度对比，抓局部 positive）。

    results 每项含 `data_type` 键；metric_fn 接收同 data_type 的结果子列表返回指标 dict。
    """
    buckets: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        buckets[r.get("data_type", "unknown")].append(r)
    return {dt: metric_fn(rs) for dt, rs in buckets.items()}
