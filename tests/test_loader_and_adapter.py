"""Tests for golden-dataset loader + ts-lab 推理适配器（clients.ts_platform）。

数据路线：本地 loader + with-data。客户端注入 fake session，无需真实平台。
"""
import json

import pytest

from benchmarks.golden_dataset.loader import list_series, load_series
from clients import ts_platform
from ts_lab.clients.ts_platform import TSPlatformClient


# ---- fake HTTP plumbing -------------------------------------------------------

class _R:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._p = payload or {}
        self.text = ""

    def json(self):
        return self._p


class _S:
    def __init__(self, resps):
        self._r = list(resps)
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None, params=None):
        self.calls.append(("POST", url, json))
        return self._r.pop(0)

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append(("GET", url, params))
        return self._r.pop(0)


@pytest.fixture
def golden(tmp_path, monkeypatch):
    samples = tmp_path / "samples"
    samples.mkdir()
    (samples / "series_001.csv").write_text("timestamp,value\n0,1.0\n1,9.0\n2,9.5\n3,1.2\n")
    (samples / "series_001.label.json").write_text(
        json.dumps({"data_type": "noisy",
                    "intervals": [{"interval": [1, 3], "type": "spike", "confidence": 0.9}]})
    )
    monkeypatch.setenv("TS_LAB_DATASET_DIR", str(tmp_path))
    return tmp_path


def test_load_series(golden):
    s = load_series("series_001")
    assert s["values"] == [1.0, 9.0, 9.5, 1.2]
    assert s["timestamps"] == ["0", "1", "2", "3"]
    assert s["data_type"] == "noisy"
    assert s["ground_truth"] == [[1, 3]]


def test_load_series_missing_raises(golden):
    with pytest.raises(FileNotFoundError):
        load_series("nope")


def test_list_series_and_data_pool(golden):
    assert list_series() == ["series_001"]
    assert ts_platform.list_data_pool() == {"items": ["series_001"], "total": 1}


def test_infer_index_annotations(golden):
    sess = _S([
        _R(200, {"run_id": "rid"}),
        _R(200, {"status": "completed", "results": [
            {"point_name": "series_001", "success": True,
             "annotations": [{"interval": [1, 3], "type": "spike"}]}]}),
    ])
    cli = TSPlatformClient(api_key="ak", session=sess)
    res = ts_platform.infer("series_001", response_format={"type": "json_schema"}, client=cli, timeout=5)
    assert res["success"] is True
    assert res["detected_anomalies"] == [{"interval": [1, 3], "type": "spike", "reason": ""}]
    assert sess.calls[0][2]["options"]["method_config"]["response_format"] == {"type": "json_schema"}


def test_infer_timestamp_annotations_mapped(golden):
    sess = _S([
        _R(200, {"run_id": "r2"}),
        _R(200, {"status": "completed", "results": [
            {"point_name": "series_001", "success": True,
             "annotations": [{"start_time": "1", "end_time": "3", "type": "spike"}]}]}),
    ])
    cli = TSPlatformClient(api_key="ak", session=sess)
    res = ts_platform.infer("series_001", client=cli, timeout=5)
    assert res["detected_anomalies"] == [{"interval": [1, 3], "type": "spike", "reason": ""}]


def test_get_raw_model_output_pending_a4():
    with pytest.raises(NotImplementedError, match="A4"):
        ts_platform.get_raw_model_output(1)
