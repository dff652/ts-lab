"""Minimal requests-based client for ts-platform.

This is the e2 route: a thin lab-local wrapper used to unblock baseline and
technique experiments. It deliberately avoids becoming the long-term platform
SDK; promote/refactor later only after the lab API surface stabilizes.
"""

from __future__ import annotations

from typing import Any

import requests


class TSPlatformError(RuntimeError):
    """Raised when ts-platform returns a non-2xx response."""


class TSPlatformClient:
    """Small wrapper around the ts-platform external inference API."""

    def __init__(
        self,
        base_url: str = "http://localhost:8100",
        *,
        timeout: int = 600,
        session: requests.Session | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/") + "/api/v1"
        self.timeout = timeout
        self.session = session or requests.Session()
        self.token: str | None = None

    def use_api_key(self, api_key: str) -> None:
        if not api_key:
            raise ValueError("api_key is required")
        self.token = api_key

    def login(self, username: str = "admin", password: str = "admin123") -> dict[str, Any]:
        data = self._post("/auth/login", {"username": username, "password": password})
        self.token = str(data["access_token"])
        return data

    def list_methods(self) -> dict[str, Any]:
        return self._get("/inference/methods")

    def infer(
        self,
        *,
        method: str,
        points: list[dict[str, Any]],
        data_source_id: int | None = None,
        options: dict[str, Any] | None = None,
        external_task_id: str | None = None,
        callback_url: str | None = None,
        async_mode: bool = False,
    ) -> dict[str, Any]:
        payload = self._build_payload(
            method=method,
            points=points,
            data_source_id=data_source_id,
            options=options,
            external_task_id=external_task_id,
            callback_url=callback_url,
        )
        suffix = "?async=true" if async_mode else ""
        return self._post(f"/inference{suffix}", payload)

    def infer_with_data(
        self,
        *,
        method: str,
        point_name: str,
        values: list[float],
        timestamps: list[str],
        options: dict[str, Any] | None = None,
        external_task_id: str | None = None,
        async_mode: bool = False,
    ) -> dict[str, Any]:
        if len(values) != len(timestamps):
            raise ValueError("values and timestamps must have the same length")
        payload: dict[str, Any] = {
            "method": method,
            "points": [
                {
                    "point_name": point_name,
                    "values": values,
                    "timestamps": timestamps,
                }
            ],
            "options": options or {},
        }
        if external_task_id:
            payload["external_task_id"] = external_task_id
        suffix = "?async=true" if async_mode else ""
        return self._post(f"/inference/with-data{suffix}", payload)

    def get_result(self, run_id: str) -> dict[str, Any]:
        return self._get(f"/inference/{run_id}")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        response = self.session.get(
            f"{self.base_url}{path}",
            headers=self._headers(),
            params=params,
            timeout=self.timeout,
        )
        return self._handle(response)

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = self.session.post(
            f"{self.base_url}{path}",
            headers=self._headers(),
            json=payload,
            timeout=self.timeout,
        )
        return self._handle(response)

    @staticmethod
    def _handle(response: requests.Response) -> dict[str, Any]:
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text[:500])
            except ValueError:
                detail = response.text[:500]
            raise TSPlatformError(f"HTTP {response.status_code}: {detail}")
        return response.json()

    @staticmethod
    def _build_payload(
        *,
        method: str,
        points: list[dict[str, Any]],
        data_source_id: int | None = None,
        options: dict[str, Any] | None = None,
        external_task_id: str | None = None,
        callback_url: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "method": method,
            "points": points,
            "options": options or {},
        }
        if data_source_id is not None:
            payload["data_source_id"] = data_source_id
        if external_task_id:
            payload["external_task_id"] = external_task_id
        if callback_url:
            payload["callback_url"] = callback_url
        return payload
