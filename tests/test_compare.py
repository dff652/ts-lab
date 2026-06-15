"""Tests for eval.compare —— paired bootstrap + McNemar + comparison_table。

RC-8 验收口径：技术增益须 delta_mean>0 且 CI 不含 0（McNemar p<0.05）。numpy 已是依赖。
"""
import pytest

from eval.compare import comparison_table, mcnemar, paired_bootstrap


# ---- paired_bootstrap ---------------------------------------------------------

def test_paired_bootstrap_reproducible():
    d = [0.1, 0.2, -0.05, 0.3, 0.15]
    assert paired_bootstrap(d, seed=42) == paired_bootstrap(d, seed=42)


def test_paired_bootstrap_all_positive_excludes_zero():
    mean, lo, hi = paired_bootstrap([0.2, 0.25, 0.3, 0.22, 0.28, 0.26, 0.24], seed=1)
    assert mean > 0
    assert lo > 0                 # CI 不含 0 → 显著
    assert lo <= mean <= hi


def test_paired_bootstrap_all_zero():
    assert paired_bootstrap([0.0, 0.0, 0.0], seed=1) == (0.0, 0.0, 0.0)


def test_paired_bootstrap_empty_raises():
    with pytest.raises(ValueError):
        paired_bootstrap([])


def test_paired_bootstrap_bad_ci_raises():
    with pytest.raises(ValueError):
        paired_bootstrap([0.1, 0.2], ci=1.5)


# ---- mcnemar ------------------------------------------------------------------

def test_mcnemar_symmetric():
    assert mcnemar(10, 3) == mcnemar(3, 10)


def test_mcnemar_no_difference_edges():
    assert mcnemar(5, 5) == 1.0      # b==c → 无证据
    assert mcnemar(0, 0) == 1.0      # 无 discordant 对


def test_mcnemar_strong_asymmetry_significant():
    assert mcnemar(20, 2) < 0.05


def test_mcnemar_continuity_increases_pvalue():
    # 连续性校正使 chi2 变小 → p 变大（更保守）
    assert mcnemar(10, 2, continuity=True) > mcnemar(10, 2, continuity=False)


def test_mcnemar_negative_raises():
    with pytest.raises(ValueError):
        mcnemar(-1, 2)


# ---- comparison_table ---------------------------------------------------------

def test_comparison_table_basic():
    base = [
        {"f1": 0.5, "correct": False},
        {"f1": 0.6, "correct": True},
        {"f1": 0.55, "correct": False},
        {"f1": 0.5, "correct": False},
    ]
    tech = [
        {"f1": 0.7, "correct": True},
        {"f1": 0.65, "correct": True},
        {"f1": 0.7, "correct": True},
        {"f1": 0.72, "correct": True},
    ]
    out = comparison_table(base, tech, metrics=("f1",))
    assert out["n"] == 4
    f1 = out["metrics"]["f1"]
    assert f1["technique_mean"] > f1["baseline_mean"]
    assert f1["delta_mean"] > 0
    # b = tech correct & base wrong = samples 0,2,3 → 3; c = base correct & tech wrong = 0
    assert out["mcnemar"]["b"] == 3
    assert out["mcnemar"]["c"] == 0
    assert 0.0 <= out["mcnemar"]["p_value"] <= 1.0


def test_comparison_table_length_mismatch_raises():
    with pytest.raises(ValueError):
        comparison_table([{"f1": 0.5}], [{"f1": 0.6}, {"f1": 0.7}])


def test_comparison_table_empty_raises():
    with pytest.raises(ValueError):
        comparison_table([], [])


def test_comparison_table_no_correct_key_skips_mcnemar():
    out = comparison_table([{"f1": 0.5}, {"f1": 0.6}], [{"f1": 0.6}, {"f1": 0.62}], metrics=("f1",))
    assert out["mcnemar"] is None
    assert out["metrics"]["f1"]["delta_mean"] > 0
