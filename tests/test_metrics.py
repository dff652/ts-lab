"""Tests for eval.metrics — inclusive-inclusive 区间语义 + Range/Point F1。

ts_quality 为可选依赖：装了则跑 point_f1 与 parity 测试，否则 skip。
"""
import pytest

from eval.metrics import iou, range_f1


def test_iou_inclusive_semantics():
    assert iou((0, 10), (0, 10)) == 1.0
    assert iou((0, 10), (5, 15)) == 6 / 16
    assert iou((0, 10), (10, 20)) == 1 / 21      # 端点共享算重叠
    assert iou((0, 10), (11, 20)) == 0.0         # 相邻不重叠
    assert iou((0, 10), (20, 30)) == 0.0
    assert iou((0, 10), (5, 15)) == iou((5, 15), (0, 10))  # 对称


def test_range_f1_perfect_match():
    m = range_f1([(0, 10), (50, 60)], [(0, 10), (50, 60)], iou_threshold=0.5)
    assert m["f1"] == 1.0
    assert m["tp_pred"] == 2 and m["fp"] == 0 and m["fn"] == 0


def test_range_f1_both_empty_is_perfect():
    m = range_f1([], [], iou_threshold=0.5)
    assert m["f1"] == 1.0


def test_range_f1_false_positive_and_negative():
    # pred 命中 gt1，多报一个 (100,110)，漏报 gt2 (200,210)
    m = range_f1([(0, 10), (100, 110)], [(0, 10), (200, 210)], iou_threshold=0.5)
    assert m["tp_pred"] == 1
    assert m["fp"] == 1
    assert m["fn"] == 1
    assert 0.0 < m["f1"] < 1.0


def test_range_f1_threshold_effect():
    # 部分重叠：IoU=6/16=0.375 → 0.3 阈值算 TP，0.5 阈值不算
    loose = range_f1([(0, 10)], [(5, 15)], iou_threshold=0.3)
    strict = range_f1([(0, 10)], [(5, 15)], iou_threshold=0.5)
    assert loose["tp_pred"] == 1
    assert strict["tp_pred"] == 0


def test_point_f1_matches_ts_quality():
    """point_f1 委托 ts_quality；装了 ts_quality 才跑（保证与平台 canonical 一致）。"""
    ev = pytest.importorskip("ts_quality.evaluation")
    from eval.metrics import point_f1

    pred = [(0, 10), (50, 60)]
    gt = [(0, 10), (50, 60)]
    length = 100
    got = point_f1(pred, gt, length)
    ref = ev.calculate_combined_metrics(
        true_intervals=[list(g) for g in gt],
        detected_intervals=[list(p) for p in pred],
        timeseries_length=length,
    )
    # 完美匹配：precision/recall/f1 = 1.0；并与 ts_quality 直接结果一致
    assert got["f1"] == pytest.approx(1.0)
    assert got["precision"] == pytest.approx(ref.get("Precision", ref.get("precision")))
