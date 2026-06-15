"""Golden dataset 本地加载器（series_id → 数据 + ground-truth）。

文件布局见 benchmarks/golden_dataset/README.md：
  samples/<series_id>.csv         # 列 timestamp,value
  samples/<series_id>.label.json  # {data_type, intervals:[{interval,type,confidence}], ...}

只用 stdlib（csv/json），不依赖 pandas，保证轻量、任意 env 可加载。
区间 ground_truth 为 [start, end] inclusive（见 techniques/types.py）。
数据集目录优先级：显式参数 > 环境变量 TS_LAB_DATASET_DIR > 本目录。
"""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Any

DEFAULT_DATASET_DIR = Path(__file__).resolve().parent  # benchmarks/golden_dataset


def _dataset_dir(dataset_dir: str | os.PathLike | None = None) -> Path:
    if dataset_dir:
        return Path(dataset_dir)
    env = os.environ.get("TS_LAB_DATASET_DIR")
    return Path(env) if env else DEFAULT_DATASET_DIR


def load_series(series_id: str, *, dataset_dir: str | os.PathLike | None = None) -> dict[str, Any]:
    """读单条序列 → {series_id, values, timestamps, data_type, ground_truth}。

    Raises:
        FileNotFoundError: 找不到 samples/<series_id>.csv。
    """
    base = _dataset_dir(dataset_dir) / "samples"
    csv_path = base / f"{series_id}.csv"
    if not csv_path.exists():
        raise FileNotFoundError(f"golden series not found: {csv_path}")

    timestamps: list[str] = []
    values: list[float] = []
    with csv_path.open(newline="") as f:
        for row in csv.DictReader(f):
            timestamps.append(str(row["timestamp"]))
            values.append(float(row["value"]))

    data_type: str | None = None
    ground_truth: list[list[int]] = []
    label_path = base / f"{series_id}.label.json"
    if label_path.exists():
        label = json.loads(label_path.read_text())
        data_type = label.get("data_type")
        ground_truth = [
            [int(iv["interval"][0]), int(iv["interval"][1])]
            for iv in label.get("intervals", [])
            if isinstance(iv.get("interval"), (list, tuple)) and len(iv["interval"]) == 2
        ]

    return {
        "series_id": series_id,
        "values": values,
        "timestamps": timestamps,
        "data_type": data_type,
        "ground_truth": ground_truth,
    }


def list_series(*, dataset_dir: str | os.PathLike | None = None) -> list[str]:
    """列出数据集中所有 series_id（按 samples/*.csv）。"""
    base = _dataset_dir(dataset_dir) / "samples"
    if not base.exists():
        return []
    return sorted(p.stem for p in base.glob("*.csv"))
