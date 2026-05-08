"""baseline.py 单元测试，用 fake client 跑通 pipeline，不依赖真 ts-platform。

验证要点：
  - 推理成功 → 透传 detected_anomalies
  - 模型说"无异常"（空 list）是合法 → baseline 不抛错
  - 推理失败 → 显式 InferenceFailure，携带 error_code / raw_text 供 debug
  - client.infer 调用参数正确（series_id / inference_mode / timeout）
"""
from __future__ import annotations

import pytest

from techniques.vl_self_refinement.baseline import InferenceFailure, detect


class FakeClient:
    """注入式 fake client，记录调用 + 返回预设响应。"""

    def __init__(self, response: dict):
        self.response = response
        self.calls: list[dict] = []

    def infer(self, series_id: str, **kwargs):
        self.calls.append({"series_id": series_id, **kwargs})
        return self.response


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------

class TestBaselineSuccess:
    def test_returns_anomalies_on_success(self):
        fake = FakeClient({
            "success": True,
            "detected_anomalies": [
                {"interval": [10, 20], "type": "spike", "reason": "jump"},
                {"interval": [50, 60], "type": "dip", "reason": "drop"},
            ],
            "raw_text": None,
            "error_code": None,
            "error_message": None,
            "latency_ms": 1230,
        })
        result = detect("series-001", client=fake)
        assert len(result) == 2
        assert result[0]["interval"] == [10, 20]
        assert result[1]["type"] == "dip"

    def test_empty_anomalies_is_legitimate(self):
        """模型说"无异常" → baseline 返回空 list，不抛错。"""
        fake = FakeClient({
            "success": True,
            "detected_anomalies": [],
            "raw_text": None,
            "error_code": None,
            "error_message": None,
            "latency_ms": 800,
        })
        assert detect("series-002", client=fake) == []

    def test_passes_inference_mode_and_timeout(self):
        """client.infer 调用参数应包含 inference_mode + timeout。"""
        fake = FakeClient({
            "success": True,
            "detected_anomalies": [],
            "raw_text": None,
            "error_code": None,
            "error_message": None,
            "latency_ms": 0,
        })
        detect("series-003", client=fake, inference_mode="grounding", timeout=60)
        assert len(fake.calls) == 1
        call = fake.calls[0]
        assert call["series_id"] == "series-003"
        assert call["inference_mode"] == "grounding"
        assert call["timeout"] == 60


# ---------------------------------------------------------------------------
# 失败路径
# ---------------------------------------------------------------------------

class TestBaselineFailure:
    def test_inference_failure_raises_with_error_code(self):
        """API 返回 success=False → InferenceFailure 携带 error_code。"""
        fake = FakeClient({
            "success": False,
            "detected_anomalies": None,
            "raw_text": None,
            "error_code": "ERR_TIMEOUT",
            "error_message": "vLLM backend timed out after 120s",
            "latency_ms": 120000,
        })
        with pytest.raises(InferenceFailure) as exc_info:
            detect("series-bad", client=fake)
        assert exc_info.value.error_code == "ERR_TIMEOUT"
        assert "timed out" in str(exc_info.value)

    def test_parse_failure_preserves_raw_text(self):
        """模型输出无法解析（success=False + raw_text）→ raw_text 进入异常便于 debug。

        这正是 robust_parser technique 入口：拿到 raw_text 后再 5 级 fallback。
        """
        fake = FakeClient({
            "success": False,
            "detected_anomalies": None,
            "raw_text": "Sorry, the image is too blurry to analyze.",
            "error_code": "ERR_PARSE",
            "error_message": "model output is not valid JSON",
            "latency_ms": 2500,
        })
        with pytest.raises(InferenceFailure) as exc_info:
            detect("series-blurry", client=fake)
        assert exc_info.value.raw_text == "Sorry, the image is too blurry to analyze."
        assert exc_info.value.error_code == "ERR_PARSE"

    def test_missing_error_message_uses_fallback(self):
        """error_message 缺失时不应崩溃，用占位文本。"""
        fake = FakeClient({
            "success": False,
            "detected_anomalies": None,
            "raw_text": None,
            "error_code": "ERR_UNKNOWN",
            "error_message": None,
            "latency_ms": 0,
        })
        with pytest.raises(InferenceFailure) as exc_info:
            detect("x", client=fake)
        assert "no message" in str(exc_info.value).lower()

    def test_contract_violation_when_success_but_none_anomalies(self):
        """client contract: success=True 必须伴随 detected_anomalies。

        违反 → 显式 CLIENT_CONTRACT_VIOLATION，不静默返回空 list。
        """
        fake = FakeClient({
            "success": True,
            "detected_anomalies": None,  # 违反契约
            "raw_text": "garbage",
            "error_code": None,
            "error_message": None,
            "latency_ms": 100,
        })
        with pytest.raises(InferenceFailure) as exc_info:
            detect("x", client=fake)
        assert exc_info.value.error_code == "CLIENT_CONTRACT_VIOLATION"


# ---------------------------------------------------------------------------
# 与 robust_parser technique 的关系
# ---------------------------------------------------------------------------

class TestBaselineVsRobustParser:
    """baseline 是 robust_parser 的对照基准。这里 doc-test 性质验证：
    同样的 raw_text，baseline 抛错 / robust_parser 能挽救 → 这是
    robust_parser technique 的设计预期。"""

    def test_baseline_fails_where_robust_parser_recovers(self):
        from techniques.vl_self_refinement.robust_parser import parse as robust_parse

        # 模型输出格式漂移（markdown 包裹），ts-platform 内部 json.loads 失败
        # → ts-platform 返回 success=False + raw_text
        bad_raw = '```json\n{"detected_anomalies": [{"interval": [1, 2], "type": "x"}]}\n```'
        fake = FakeClient({
            "success": False,
            "detected_anomalies": None,
            "raw_text": bad_raw,
            "error_code": "ERR_PARSE",
            "error_message": "JSON parse error",
            "latency_ms": 1000,
        })

        # baseline 直接抛 —— 这是不增强基线的真实表现
        with pytest.raises(InferenceFailure) as exc_info:
            detect("x", client=fake)
        assert exc_info.value.raw_text == bad_raw

        # robust_parser 能从同样的 raw_text 救出来 —— 这就是 technique 的增益
        recovered = robust_parse(bad_raw)
        assert recovered and recovered[0]["interval"] == [1, 2]
