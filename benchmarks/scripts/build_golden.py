"""构建 ts-lab v1-pilot golden dataset（从 /home/share 真实标注 + 时序）。

输入：
  - 标注：黄金数据集...多测点标注结果.json（506 条 / 98 点，start/end 为墙钟 ISO datetime）
  - 时序：/home/share/data/data100/<pointName>.csv（列 time(+08:00),value，1s 采样，~15M 行）
输出（写到 benchmarks/golden_dataset/）：
  - samples/<point>.csv          列 timestamp,value（M4 降采样后）
  - samples/<point>.label.json   {data_type, source, annotators, intervals:[{interval:[s,e] inclusive,type,confidence}]}
  - manifest.json                samples / distribution / kappa_score=null + 说明

设计：per-point 全段 M4(min/max 保形) → 标注墙钟时间 searchsorted 落到降采样轴 → 整数 index 区间。
仅 stdlib + numpy（无 pandas）。两次流式扫描原始 CSV：第一次读值做 M4，第二次取选中行的时间戳。
区间 [start,end] inclusive（对齐 ts_quality / techniques.types）。

用法：
  python -m benchmarks.scripts.build_golden --max-samples 50 --n-out 1200 --seed 42
  python -m benchmarks.scripts.build_golden --points LI_33101.PV   # 只跑指定点（调试）
"""
from __future__ import annotations

import argparse
import csv
import json
import random
from array import array
from datetime import datetime
from pathlib import Path

import numpy as np

LABELS_PATH = "/home/share/黄金数据集测试项目-_20260428_144738_多测点标注结果.json"
DATA100 = Path("/home/share/data/data100")
SOURCE_DEVICE = "root.zhlh_202307_202412.ZHLH_4C_1216"

_ROOT = Path(__file__).resolve().parents[1] / "golden_dataset"   # benchmarks/golden_dataset
SAMPLES_DIR = _ROOT / "samples"
MANIFEST = _ROOT / "manifest.json"


def _parse_naive(s: str) -> datetime:
    """'2023-07-27 00:00:00+08:00' / '2024-07-26 02:06:26.000000' → naive 墙钟 datetime。"""
    return datetime.fromisoformat(s.strip()).replace(tzinfo=None)


def load_labels(path: str = LABELS_PATH) -> dict[str, list[dict]]:
    """point -> [{start, end, type, source, annotator}]（start/end 为 naive datetime）。"""
    records = json.load(open(path, encoding="utf-8"))
    by_point: dict[str, list[dict]] = {}
    for r in records:
        by_point.setdefault(r["pointName"], []).append({
            "start": _parse_naive(r["start"]),
            "end": _parse_naive(r["end"]),
            "type": r.get("labelName", ""),
            "annotator": r.get("userName", ""),
        })
    return by_point


def m4_indices(vals: np.ndarray, n_out: int) -> np.ndarray:
    """min/max 保形降采样：返回选中的原始索引（升序、去重）。保留首尾 + 每桶极值。"""
    n = len(vals)
    if n <= n_out:
        return np.arange(n)
    buckets = max(1, n_out // 2)
    edges = np.linspace(0, n, buckets + 1).astype(int)
    keep = {0, n - 1}
    for b in range(buckets):
        lo, hi = int(edges[b]), int(edges[b + 1])
        if hi <= lo:
            continue
        seg = vals[lo:hi]
        if np.all(np.isnan(seg)):
            keep.add(lo)
            continue
        keep.add(lo + int(np.nanargmin(seg)))
        keep.add(lo + int(np.nanargmax(seg)))
    return np.array(sorted(keep))


def _read_values(fp: Path) -> np.ndarray:
    """流式读 value 列（第 2 列）为 float 数组（不解析时间，省内存/时间）。"""
    vals = array("d")
    with open(fp, encoding="utf-8-sig", newline="") as f:
        r = csv.reader(f)
        next(r, None)  # header
        for row in r:
            try:
                vals.append(float(row[1]))
            except (ValueError, IndexError):
                vals.append(float("nan"))
    return np.frombuffer(vals, dtype=np.float64)


def _read_times_at(fp: Path, sel: np.ndarray) -> list[str]:
    """第二遍扫描，取选中行的原始时间戳字符串。"""
    want = {int(i) for i in sel}
    got: dict[int, str] = {}
    with open(fp, encoding="utf-8-sig", newline="") as f:
        r = csv.reader(f)
        next(r, None)
        for i, row in enumerate(r):
            if i in want:
                got[i] = row[0]
                if len(got) == len(want):
                    break
    return [got[int(i)] for i in sel]


def _infer_data_type(v: np.ndarray) -> str:
    """轻量波形启发式 → step/noisy/constant/continuous（pilot 用，非权威）。"""
    v = v[~np.isnan(v)]
    if len(v) < 3:
        return "constant"
    rng = float(np.max(v) - np.min(v))
    mean_abs = float(abs(np.mean(v))) + 1e-9
    if rng < 1e-9 or float(np.std(v)) / mean_abs < 0.01:
        return "constant"
    d = np.abs(np.diff(v))
    dstd = float(np.std(d)) + 1e-9
    big_jumps = int(np.sum(d > float(np.mean(d)) + 5 * dstd))
    if 3 <= big_jumps < len(v) * 0.02:
        return "step"
    if float(np.std(d)) / (float(np.std(v)) + 1e-9) > 0.5:
        return "noisy"
    return "continuous"


def _to_index_interval(ds_times: np.ndarray, t0: datetime, t1: datetime, n: int) -> list[int]:
    """墙钟 [t0,t1] → 降采样轴 inclusive 整数区间，零时长→单点，clamp [0,n-1]。"""
    i_lo = int(np.searchsorted(ds_times, np.datetime64(t0), side="left"))
    i_hi = int(np.searchsorted(ds_times, np.datetime64(t1), side="right")) - 1
    if i_hi < i_lo:
        i_hi = i_lo
    i_lo = max(0, min(i_lo, n - 1))
    i_hi = max(0, min(i_hi, n - 1))
    return [i_lo, i_hi]


def build_one(point: str, labels: list[dict], n_out: int) -> dict | None:
    fp = DATA100 / f"{point}.csv"
    if not fp.exists():
        print(f"  !! 缺时序 {fp}"); return None
    vals = _read_values(fp)
    sel = m4_indices(vals, n_out)
    ds_vals = vals[sel]
    ds_times_str = _read_times_at(fp, sel)
    ds_dt = [_parse_naive(s) for s in ds_times_str]
    ds_times = np.array([np.datetime64(d) for d in ds_dt])
    n = len(ds_vals)

    intervals = []
    for lb in labels:
        s, e = _to_index_interval(ds_times, lb["start"], lb["end"], n)
        intervals.append({"interval": [s, e], "type": lb["type"], "confidence": 1.0})
    intervals.sort(key=lambda x: x["interval"])

    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    with open(SAMPLES_DIR / f"{point}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["timestamp", "value"])
        for d, v in zip(ds_dt, ds_vals):
            w.writerow([d.isoformat(sep=" "), v])

    data_type = _infer_data_type(ds_vals)
    label_obj = {
        "data_type": data_type,
        "source": f"iotdb:{SOURCE_DEVICE}#{point}",
        "annotators": sorted({lb["annotator"] for lb in labels}),
        "intervals": intervals,
    }
    (SAMPLES_DIR / f"{point}.label.json").write_text(json.dumps(label_obj, ensure_ascii=False, indent=2))
    return {"series_id": point, "n_points": n, "data_type": data_type,
            "n_intervals": len(intervals), "types": [lb["type"] for lb in labels],
            "annotators": [lb["annotator"] for lb in labels]}


def build(max_samples: int, n_out: int, seed: int, only: list[str] | None) -> dict:
    by_point = load_labels()
    points = sorted(by_point)
    if only:
        points = [p for p in only if p in by_point]
    else:
        rare = [p for p in points if any(l["type"] == "数据中断" for l in by_point[p])]
        rest = [p for p in points if p not in rare]
        random.Random(seed).shuffle(rest)
        points = (rare + rest)[:max_samples]

    metas = []
    for i, p in enumerate(points, 1):
        print(f"[{i}/{len(points)}] {p} ({len(by_point[p])} labels)", flush=True)
        m = build_one(p, by_point[p], n_out)
        if m:
            metas.append(m)

    dist_type: dict[str, int] = {}
    label_kinds: dict[str, int] = {}
    annotators: set[str] = set()
    for m in metas:
        dist_type[m["data_type"]] = dist_type.get(m["data_type"], 0) + 1
        for t in m["types"]:
            label_kinds[t] = label_kinds.get(t, 0) + 1
        annotators.update(m["annotators"])

    manifest = {
        "version": "v1-pilot",
        "created": None,
        "source": f"iotdb:{SOURCE_DEVICE}",
        "source_labels": LABELS_PATH,
        "samples": len(metas),
        "n_out_m4": n_out,
        "distribution": {"data_type": dist_type, "label_kind": label_kinds, "negative_samples": 0},
        "annotators": sorted(annotators),
        "kappa_score": None,
        "kappa_note": "实质单标注人（标注组长 501/506，system 5/506，点级零重叠）→ kappa 不可算",
        "leakage_risk": "low（生产真实数据，非公开集）",
        "notes": "per-point 全段 M4(min/max 保形) → 标注墙钟 searchsorted 落 index；负样本缺(98 点皆有标注)，FP 率本轮不可测。",
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print(f"\n✅ {len(metas)} samples → {SAMPLES_DIR}")
    print(f"   data_type: {dist_type}\n   label_kind: {label_kinds}\n   manifest: {MANIFEST}")
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-samples", type=int, default=50)
    ap.add_argument("--n-out", type=int, default=1200)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--points", nargs="*", default=None)
    args = ap.parse_args()
    build(args.max_samples, args.n_out, args.seed, args.points)
