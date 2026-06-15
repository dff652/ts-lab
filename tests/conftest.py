"""Shared test helpers for ts-lab (fake HTTP plumbing for client/adapter tests)."""
from __future__ import annotations


class FakeResponse:
    """最小 requests.Response 替身。"""

    def __init__(self, status_code: int = 200, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = ""

    def json(self) -> dict:
        return self._payload


class FakeSession:
    """按序返回预置响应，记录每次调用 (verb, url, body)。"""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls: list[tuple] = []

    def post(self, url, headers=None, json=None, timeout=None, params=None):
        self.calls.append(("POST", url, json))
        return self._responses.pop(0)

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append(("GET", url, params))
        return self._responses.pop(0)
