"""Tests for benchmarks.run_benchmark —— 离线 mock 冒烟（无平台/数据/ts_quality 依赖）。"""
import os

import pytest

from benchmarks import run_benchmark as rb


def test_load_technique_baseline():
    assert callable(rb._load_technique("baseline"))


def test_load_technique_unknown_raises():
    with pytest.raises(ValueError):
        rb._load_technique("does_not_exist")


def test_run_mock_aggregate():
    res = rb._run_mock("baseline", write=False, out_dir=rb.REPORTS_ROOT)
    agg = res["aggregate"]
    assert agg["overall"]["n"] == 3
    assert set(agg["by_data_type"]) == {"noisy", "constant", "continuous"}
    ps = {r["series_id"]: r for r in res["per_sample"]}
    assert ps["m1"]["correct"] is True          # 命中
    assert ps["m2"]["correct"] is False         # 漏报
    assert ps["m3"]["correct"] is True          # 负样本 both empty → f1=1.0


def test_run_mock_writes_reports(tmp_path):
    res = rb._run_mock("baseline", write=True, out_dir=tmp_path)
    csv_p, md_p = res["report_paths"]["csv"], res["report_paths"]["md"]
    assert os.path.exists(csv_p) and os.path.exists(md_p)
    md = open(md_p, encoding="utf-8").read()
    assert "总体" in md and "data_type" in md


def test_compare_two_identical_runs():
    a = rb._run_mock("baseline", write=False, out_dir=rb.REPORTS_ROOT)
    b = rb._run_mock("baseline", write=False, out_dir=rb.REPORTS_ROOT)
    out = rb.compare(a, b, metrics=("f1",))
    assert out["n"] == 3
    assert out["metrics"]["f1"]["delta_mean"] == 0.0   # 同 run → 无差异
    assert out["mcnemar"]["b"] == 0 and out["mcnemar"]["c"] == 0
