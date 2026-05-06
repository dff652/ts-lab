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
