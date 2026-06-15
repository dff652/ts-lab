"""Pairwise technique comparison with significance tests.

See ts-platform/docs/design-vl-self-refinement.md §10.3 + ts-lab/docs/benchmark-methodology.md §统计显著性.

Methods:
- Paired Bootstrap: 1000 resamples for confidence interval
- McNemar's test: paired binary outcome (TP/non-TP per sample)

Critical: every reported delta must come with CI + p-value.
"None of these techniques are meaningful without proper statistics."

区间/指标语义统一见 eval/metrics.py（[start,end] inclusive，point_f1 委托 ts_quality）。
RC-8 验收口径：技术增益须 delta_mean>0 且 CI 不含 0（且 McNemar p<0.05）。
"""
from __future__ import annotations

import math
from typing import Sequence

import numpy as np


def paired_bootstrap(
    diffs: Sequence[float] | np.ndarray,
    n_iters: int = 1000,
    ci: float = 0.95,
    seed: int = 42,
) -> tuple[float, float, float]:
    """Bootstrap confidence interval for paired difference.

    Args:
        diffs: Per-sample (technique - baseline) differences.
        n_iters: Bootstrap iterations.
        ci: Confidence level (e.g., 0.95).
        seed: Random seed for reproducibility.

    Returns:
        (mean, ci_lower, ci_upper) —— mean 为观测均值，CI 为 bootstrap 重采样均值的 percentile 区间。

    Raises:
        ValueError: diffs 为空 或 ci 不在 (0,1)（显式失败，不静默兜底）。
    """
    arr = np.asarray(diffs, dtype=float).ravel()
    n = arr.size
    if n == 0:
        raise ValueError("paired_bootstrap: diffs 为空（需至少 1 个配对差值）")
    if not (0.0 < ci < 1.0):
        raise ValueError(f"paired_bootstrap: ci 必须在 (0,1)，收到 {ci}")

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_iters, n))      # 向量化重采样（含放回）
    boot_means = arr[idx].mean(axis=1)
    alpha = 1.0 - ci
    lo, hi = np.percentile(boot_means, [100 * alpha / 2.0, 100 * (1.0 - alpha / 2.0)])
    return float(arr.mean()), float(lo), float(hi)


def mcnemar(b: int, c: int, continuity: bool = True) -> float:
    """McNemar's chi-square test, returns p-value.

    Args:
        b: Count of (technique=correct, baseline=wrong).
        c: Count of (technique=wrong, baseline=correct).
        continuity: Apply continuity correction (recommended for small N).

    Returns:
        Two-sided p-value（df=1 卡方生存函数，免 scipy：P(X>chi2)=erfc(sqrt(chi2/2))）。
        无 discordant 对（b+c==0）→ 1.0（无差异证据）。

    Raises:
        ValueError: b 或 c 为负。
    """
    b = int(b)
    c = int(c)
    if b < 0 or c < 0:
        raise ValueError(f"mcnemar: b/c 必须为非负计数，收到 b={b} c={c}")
    n = b + c
    if n == 0:
        return 1.0
    diff = abs(b - c)
    if continuity:
        diff = max(0, diff - 1)
    chi2 = (diff * diff) / n
    return float(math.erfc(math.sqrt(chi2 / 2.0)))


def comparison_table(
    baseline_results: list[dict],
    technique_results: list[dict],
    *,
    metrics: Sequence[str] = ("f1",),
    correct_key: str = "correct",
    ci: float = 0.95,
    continuity: bool = True,
) -> dict:
    """Build comparison table with mean / CI / p-value per metric.

    契约：baseline_results / technique_results 是**按样本下标对齐**的等长列表，每项为 dict：
      - 含 `metrics` 中各指标的浮点值（如 {"f1": 0.62, ...}）；
      - 可选含 `correct_key`（bool，样本级 TP/non-TP），两表都有时才算 McNemar。
    （Phase 3 benchmarks/run_benchmark.py 的逐样本产出须遵此形状。）

    Returns:
        {
          "n": int,
          "metrics": {
             "<m>": {baseline_mean, technique_mean, delta_mean, ci_lower, ci_upper, ci_level, significant},
             ...
          },
          "mcnemar": {b, c, p_value, significant_05} | None,
        }
        significant = CI 不含 0（two-sided）；方向看 delta_mean 符号。

    Raises:
        ValueError: 两表不等长 / 为空。
        KeyError: 某结果缺指标键（显式失败）。
    """
    if len(baseline_results) != len(technique_results):
        raise ValueError(
            f"comparison_table: 配对要求等长，baseline={len(baseline_results)} "
            f"technique={len(technique_results)}"
        )
    n = len(baseline_results)
    if n == 0:
        raise ValueError("comparison_table: 结果为空")

    out_metrics: dict[str, dict] = {}
    for m in metrics:
        base = np.array([float(r[m]) for r in baseline_results], dtype=float)
        tech = np.array([float(r[m]) for r in technique_results], dtype=float)
        delta_mean, lo, hi = paired_bootstrap(tech - base, ci=ci)
        out_metrics[m] = {
            "baseline_mean": float(base.mean()),
            "technique_mean": float(tech.mean()),
            "delta_mean": delta_mean,
            "ci_lower": lo,
            "ci_upper": hi,
            "ci_level": ci,
            "significant": bool(lo > 0 or hi < 0),  # CI 不含 0
        }

    mcnemar_out = None
    has_correct = all(correct_key in r for r in baseline_results) and all(
        correct_key in r for r in technique_results
    )
    if has_correct:
        b = sum(
            1 for rb, rt in zip(baseline_results, technique_results)
            if rt[correct_key] and not rb[correct_key]
        )
        c = sum(
            1 for rb, rt in zip(baseline_results, technique_results)
            if rb[correct_key] and not rt[correct_key]
        )
        p = mcnemar(b, c, continuity=continuity)
        mcnemar_out = {"b": b, "c": c, "p_value": p, "significant_05": bool(p < 0.05)}

    return {"n": n, "metrics": out_metrics, "mcnemar": mcnemar_out}
