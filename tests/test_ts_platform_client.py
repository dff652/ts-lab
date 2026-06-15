"""Unit tests for the lab-local ts-platform thin client."""

import pytest

from ts_lab.clients.ts_platform import TSPlatformClient


def test_build_payload_minimal():
    payload = TSPlatformClient._build_payload(
        method="qwen",
        points=[{"point_name": "p", "path": "root.p"}],
    )

    assert payload == {
        "method": "qwen",
        "points": [{"point_name": "p", "path": "root.p"}],
        "options": {},
    }


def test_build_payload_optional_fields():
    payload = TSPlatformClient._build_payload(
        method="qwen",
        data_source_id=7,
        points=[{"point_name": "p", "path": "root.p"}],
        options={"n_downsample": 1000},
        external_task_id="lab-1",
        callback_url="http://callback",
    )

    assert payload["data_source_id"] == 7
    assert payload["options"] == {"n_downsample": 1000}
    assert payload["external_task_id"] == "lab-1"
    assert payload["callback_url"] == "http://callback"


def test_headers_include_bearer_token():
    client = TSPlatformClient()
    client.use_api_key("ak-test")

    assert client._headers()["Authorization"] == "Bearer ak-test"


def test_with_data_length_validation():
    client = TSPlatformClient()

    with pytest.raises(ValueError, match="same length"):
        client.infer_with_data(
            method="qwen",
            point_name="p",
            values=[1.0, 2.0],
            timestamps=["2026-01-01T00:00:00Z"],
        )


# ---- B1 扩展：response_format 透传 / poll 容错 / 结果归一化 ----------------------

class _FakeResp:
    def __init__(self, status=200, payload=None, text=""):
        self.status_code = status
        self._payload = payload if payload is not None else {}
        self.text = text

    def json(self):
        return self._payload


class _FakeSession:
    """按顺序返回预置响应，记录每次调用的 (verb, url, body)。"""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None, params=None):
        self.calls.append(("POST", url, json))
        return self._responses.pop(0)

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append(("GET", url, params))
        return self._responses.pop(0)


def test_response_format_injected_into_method_config():
    sess = _FakeSession([_FakeResp(200, {"success": True, "results": []})])
    client = TSPlatformClient(api_key="ak", session=sess)
    client.infer_with_data(
        method="qwen", point_name="p", values=[1.0], timestamps=["t0"],
        response_format={"type": "json_schema"}, inference_mode="grounding",
        async_mode=False,
    )
    _, url, payload = sess.calls[0]
    assert url.endswith("/inference/with-data")
    mc = payload["options"]["method_config"]
    assert mc["response_format"] == {"type": "json_schema"}
    assert mc["inference_mode"] == "grounding"


def test_submit_with_data_returns_run_id():
    sess = _FakeSession([_FakeResp(200, {"run_id": "rid-1"})])
    client = TSPlatformClient(api_key="ak", session=sess)
    assert client.submit_with_data(
        method="qwen", point_name="p", values=[1.0], timestamps=["t0"]
    ) == "rid-1"


def test_poll_result_tolerates_initial_404_then_completes():
    sess = _FakeSession([
        _FakeResp(404),
        _FakeResp(200, {"status": "running"}),
        _FakeResp(200, {"status": "completed", "results": []}),
    ])
    client = TSPlatformClient(api_key="ak", session=sess)
    out = client.poll_result("rid", poll_interval=0, poll_timeout=5)
    assert out["status"] == "completed"


def test_normalize_result_timestamp_annotations_to_index():
    resp = {"results": [{"point_name": "p", "success": True,
                         "annotations": [{"start_time": "t1", "end_time": "t3", "type": "spike"}]}]}
    out = TSPlatformClient.normalize_result(
        resp, point_name="p", timestamps=["t0", "t1", "t2", "t3"]
    )
    assert out["success"] is True
    assert out["detected_anomalies"] == [{"interval": [1, 3], "type": "spike", "reason": ""}]


def test_normalize_result_index_annotations_and_raw_text():
    resp = {"success": True, "results": [{
        "point_name": "p", "success": True,
        "annotations": [{"interval": [5, 9], "type": "dip", "reason": "x"}],
        "raw_model_output": "{...}",
    }]}
    out = TSPlatformClient.normalize_result(resp, point_name="p")
    assert out["detected_anomalies"] == [{"interval": [5, 9], "type": "dip", "reason": "x"}]
    assert out["raw_text"] == "{...}"
