"""Benchmark runner: technique × golden dataset → metrics.

Usage:
    python -m benchmarks.run_benchmark --technique baseline --dataset v1-pilot
    python -m benchmarks.run_benchmark --technique baseline --mock        # 离线冒烟（无平台/无数据）

See ts-platform/docs/design-vl-self-refinement.md §10 + docs/benchmark-methodology.md.

Output: eval/reports/<technique>-<dataset>-<timestamp>.{csv,md}

设计（方案 D orchestrator 雏形）：
  动态加载技术 → loader 取样本 → 逐样本 detect() → eval/metrics 算指标(per data_type)
  → eval/compare 做配对显著性 → CSV + Markdown 报告。
  技术只依赖抽象 client（依赖注入）：真跑注入 clients.ts_platform；冒烟注入 _MockClient。

重 import（numpy/ts_quality）全部惰性，保证 `import benchmarks.run_benchmark` 轻量（smoke 不破）。
区间语义 [start,end] inclusive（见 eval/metrics.py）。
"""
from __future__ import annotations

import argparse
import csv
import importlib
import time
from pathlib import Path
from typing import Any, Callable

GOLDEN_ROOT = Path(__file__).parent / "golden_dataset"
REPORTS_ROOT = Path(__file__).parent.parent / "eval" / "reports"

# 技术名 → 模块路径（当前主线全在 vl_self_refinement 下）
_TECHNIQUE_PKG = "techniques.vl_self_refinement"

# 单样本判定 correct 的 Range-F1@0.5 阈值（McNemar 用）
DEFAULT_CORRECT_THRESHOLD = 0.5


def _load_technique(name: str) -> Callable:
    """动态 import techniques.vl_self_refinement.<name>，返回其 detect 函数。"""
    try:
        mod = importlib.import_module(f"{_TECHNIQUE_PKG}.{name}")
    except ModuleNotFoundError as e:
        raise ValueError(f"未知技术 {name!r}（应是 {_TECHNIQUE_PKG} 下的模块名）") from e
    detect = getattr(mod, "detect", None)
    if not callable(detect):
        raise ValueError(f"技术 {name!r} 缺少 detect() 函数")
    return detect


def _load_dataset(version: str = "v1-pilot", *, dataset_dir: str | Path | None = None) -> list[dict]:
    """从 golden_dataset 读全部样本 → [{series_id, values, timestamps, data_type, ground_truth, length}]。"""
    from benchmarks.golden_dataset.loader import list_series, load_series

    root = Path(dataset_dir) if dataset_dir else GOLDEN_ROOT
    out: list[dict] = []
    for sid in list_series(dataset_dir=root):
        s = load_series(sid, dataset_dir=root)
        s["length"] = len(s["values"])
        out.append(s)
    return out


def _intervals(anomalies: list[dict]) -> list[tuple[int, int]]:
    """AnomalyInterval list → [(s,e), ...]（取 interval 字段）。"""
    return [tuple(a["interval"]) for a in anomalies if isinstance(a.get("interval"), (list, tuple))]


def evaluate_sample(
    detect_fn: Callable,
    sample: dict,
    *,
    client: Any,
    inference_mode: str = "text",
    timeout: int = 120,
    correct_threshold: float = DEFAULT_CORRECT_THRESHOLD,
) -> dict:
    """跑一条样本 → 指标 dict（含计时 + correct 标志，供 comparison_table/McNemar 用）。"""
    from eval.metrics import point_f1, range_f1

    gt = [tuple(iv) for iv in sample.get("ground_truth", [])]
    length = sample.get("length") or len(sample.get("values", []))

    t0 = time.monotonic()
    try:
        pred_raw = detect_fn(sample["series_id"], client=client, inference_mode=inference_mode, timeout=timeout)
        error = None
    except Exception as e:  # 技术失败不应中断整轮 benchmark；记错、计 0 分
        pred_raw = []
        error = f"{type(e).__name__}: {e}"
    latency_ms = int((time.monotonic() - t0) * 1000)

    pred = _intervals(pred_raw) if not error else []
    r05 = range_f1(pred, gt, iou_threshold=0.5)
    r03 = range_f1(pred, gt, iou_threshold=0.3)

    # point_f1 委托 ts_quality（可选依赖）；未装则记 None，不阻断
    try:
        pf1 = point_f1(pred, gt, length)["f1"]
    except ImportError:
        pf1 = None

    return {
        "series_id": sample["series_id"],
        "data_type": sample.get("data_type") or "unknown",
        "f1": r05["f1"],
        "f1_iou03": r03["f1"],
        "point_f1": pf1,
        "precision": r05["precision"],
        "recall": r05["recall"],
        "mean_iou": r05["mean_iou_tp"],
        "correct": bool(r05["f1"] >= correct_threshold),
        "latency_ms": latency_ms,
        "error": error,
    }


def _mean(vals: list) -> float | None:
    """均值，跳过非数值（如 ts_quality 未装时 point_f1 为 None）；无数值返回 None。"""
    nums = [v for v in vals if isinstance(v, (int, float))]
    return round(sum(nums) / len(nums), 4) if nums else None


_AGG_FIELDS = ("f1", "f1_iou03", "point_f1", "precision", "recall", "mean_iou", "latency_ms")


def aggregate(per_sample: list[dict]) -> dict:
    """总体 + 按 data_type 的均值聚合。"""
    def _agg(rows: list[dict]) -> dict:
        d = {f: _mean([r[f] for r in rows]) for f in _AGG_FIELDS}
        d["n"] = len(rows)
        return d

    overall = _agg(per_sample)
    overall["error_count"] = sum(1 for r in per_sample if r.get("error"))
    by_type = {
        dt: _agg([r for r in per_sample if r["data_type"] == dt])
        for dt in sorted({r["data_type"] for r in per_sample})
    }
    return {"overall": overall, "by_data_type": by_type}


def run(
    technique_name: str,
    dataset_version: str = "v1-pilot",
    *,
    client: Any = None,
    dataset: list[dict] | None = None,
    inference_mode: str = "text",
    timeout: int = 120,
    write: bool = True,
    out_dir: str | Path = REPORTS_ROOT,
    timestamp: str | None = None,
) -> dict:
    """跑一个技术 × 数据集，返回 {technique, dataset, per_sample, aggregate, report_paths}。

    client/dataset 可注入（测试/冒烟）；默认 client = clients.ts_platform 模块、dataset = golden。
    """
    detect_fn = _load_technique(technique_name)
    if dataset is None:
        dataset = _load_dataset(dataset_version)
    if client is None:
        from clients import ts_platform as client  # 默认真客户端（lab adapter）

    per_sample = [
        evaluate_sample(detect_fn, s, client=client, inference_mode=inference_mode, timeout=timeout)
        for s in dataset
    ]
    agg = aggregate(per_sample)
    result = {
        "technique": technique_name,
        "dataset": dataset_version,
        "per_sample": per_sample,
        "aggregate": agg,
        "report_paths": {},
    }
    if write:
        result["report_paths"] = write_reports(
            result, out_dir=out_dir, timestamp=timestamp or time.strftime("%Y%m%d-%H%M%S")
        )
    return result


def compare(baseline_run: dict, technique_run: dict, *, metrics=("f1", "f1_iou03", "precision", "recall")) -> dict:
    """配对显著性对比（依赖 eval.compare）。两 run 须同序同样本。"""
    from eval.compare import comparison_table

    return comparison_table(
        baseline_run["per_sample"], technique_run["per_sample"], metrics=metrics, correct_key="correct"
    )


# ---- 报告输出 ----------------------------------------------------------------

def write_reports(result: dict, *, out_dir: str | Path, timestamp: str) -> dict[str, str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{result['technique']}-{result['dataset']}-{timestamp}"
    csv_path = out / f"{stem}.csv"
    md_path = out / f"{stem}.md"
    _write_csv(csv_path, result["per_sample"])
    _write_md(md_path, result)
    return {"csv": str(csv_path), "md": str(md_path)}


def _write_csv(path: Path, per_sample: list[dict]) -> None:
    cols = ["series_id", "data_type", "f1", "f1_iou03", "point_f1",
            "precision", "recall", "mean_iou", "correct", "latency_ms", "error"]
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in per_sample:
            w.writerow({c: r.get(c) for c in cols})


def _fmt(v) -> str:
    return "—" if v is None else (f"{v:.4f}" if isinstance(v, float) else str(v))


def _write_md(path: Path, result: dict) -> None:
    agg = result["aggregate"]
    ov = agg["overall"]
    lines = [
        f"# benchmark — {result['technique']} × {result['dataset']}",
        "",
        f"- 样本数 N：{ov['n']}（失败 {ov['error_count']}）",
        f"- 技术：`techniques/vl_self_refinement/{result['technique']}.py`",
        "",
        "## 总体",
        "",
        "| 指标 | 值 |",
        "|---|---|",
        f"| F1 (Range, IoU=0.5) | {_fmt(ov['f1'])} |",
        f"| F1 (Range, IoU=0.3) | {_fmt(ov['f1_iou03'])} |",
        f"| F1 (Point) | {_fmt(ov['point_f1'])} |",
        f"| Precision | {_fmt(ov['precision'])} |",
        f"| Recall | {_fmt(ov['recall'])} |",
        f"| Mean IoU (TP) | {_fmt(ov['mean_iou'])} |",
        f"| Latency mean (ms) | {_fmt(ov['latency_ms'])} |",
        "",
        "## 按 data_type 分层",
        "",
        "| data_type | N | F1@0.5 | F1@0.3 | Precision | Recall |",
        "|---|---|---|---|---|---|",
    ]
    for dt, m in agg["by_data_type"].items():
        lines.append(
            f"| {dt} | {m['n']} | {_fmt(m['f1'])} | {_fmt(m['f1_iou03'])} | {_fmt(m['precision'])} | {_fmt(m['recall'])} |"
        )
    fails = [r for r in result["per_sample"] if not r["correct"]]
    lines += ["", "## Failure cases（correct=False）", ""]
    lines += [f"- `{r['series_id']}` ({r['data_type']}): F1@0.5={_fmt(r['f1'])}"
              + (f" error={r['error']}" if r.get("error") else "") for r in fails] or ["- （无）"]
    lines.append("")
    path.write_text("\n".join(lines))


# ---- 离线冒烟（mock dataset + mock client，无平台/无数据依赖）-----------------

class _MockClient:
    """按 series_id 返回预置 InferResult，供离线冒烟。"""

    def __init__(self, preds: dict[str, list[dict]]):
        self._preds = preds

    def infer(self, series_id: str, **kwargs) -> dict:
        return {
            "success": True,
            "detected_anomalies": self._preds.get(series_id, []),
            "raw_text": None,
            "error_code": None,
            "error_message": None,
            "latency_ms": 5,
        }


def _mock_dataset() -> list[dict]:
    return [
        {"series_id": "m1", "values": [1.0, 1.0, 9.0, 9.5, 1.0, 1.0], "timestamps": list("012345"),
         "data_type": "noisy", "ground_truth": [[2, 3]], "length": 6,
         "_mock_pred": [{"interval": [2, 3], "type": "spike", "reason": ""}]},   # 命中
        {"series_id": "m2", "values": [0.0] * 8, "timestamps": list("01234567"),
         "data_type": "constant", "ground_truth": [[4, 5]], "length": 8,
         "_mock_pred": []},                                                       # 漏报
        {"series_id": "m3", "values": [1.0, 2.0, 3.0, 2.0, 1.0], "timestamps": list("01234"),
         "data_type": "continuous", "ground_truth": [], "length": 5,
         "_mock_pred": []},                                                       # 负样本，正确
    ]


def _run_mock(technique_name: str, *, write: bool, out_dir: str | Path) -> dict:
    ds = _mock_dataset()
    client = _MockClient({s["series_id"]: s["_mock_pred"] for s in ds})
    return run(technique_name, "mock", client=client, dataset=ds, write=write, out_dir=out_dir)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--technique", required=True, help="e.g. baseline, robust_parser")
    parser.add_argument("--dataset", default="v1-pilot")
    parser.add_argument("--mock", action="store_true", help="离线冒烟（mock 数据 + mock 客户端）")
    parser.add_argument("--no-write", action="store_true", help="不写报告文件")
    parser.add_argument("--out", default=str(REPORTS_ROOT))
    args = parser.parse_args()

    res = (_run_mock(args.technique, write=not args.no_write, out_dir=args.out)
           if args.mock else
           run(args.technique, args.dataset, write=not args.no_write, out_dir=args.out))
    import json
    print(json.dumps(res["aggregate"], ensure_ascii=False, indent=2))
    if res["report_paths"]:
        print("reports:", res["report_paths"])
