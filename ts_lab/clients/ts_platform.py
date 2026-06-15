"""ts-platform 推理平台客户端（B1：vendor `ts-quality-evaluator` 生产客户端后扩展）。

来源：`ts-quality-evaluator/ts_evaluator/client.py::TSPlatformClient`（生产验证），
合并 ts-lab 既有可测设计（session 注入 / use_api_key / _build_payload 静态方法）。

相对 evaluator 客户端新增（服务 ts-lab 推理增强场景）：
- `(connect, read)` 分离超时（连接 fast-fail，读超时容大耗时推理）
- 异步 `submit + poll_result`（轮询容错：前 3 次 404 容忍 + 瞬时网络重试 + 进度节流）
- `error_id` 提取 + `describe_platform_error` 分类（跨系统排查）
- **`response_format` 透传**（注入 `options.method_config`，对接平台 A1）
- `health()`、`normalize_result()`（平台响应 → ts-lab InferResult：index 区间 + raw_text）

契约语义见 docs/api-migration-plan.md §B1 + docs/integration-sop.md。
区间统一 `[start, end]` inclusive（见 techniques/types.py）。
"""
from __future__ import annotations

import time
from typing import Any

import requests


class TSPlatformError(RuntimeError):
    """ts-platform 返回非 2xx（携带 status_code / error_id 便于排查）。"""

    def __init__(self, message: str, *, status_code: int | None = None, error_id: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.error_id = error_id


def _extract_error_id(resp: requests.Response) -> str:
    """从平台错误响应抽 error_id（跨系统追踪 ID）。失败返回 '?'。"""
    try:
        body = resp.json()
        return body.get("error_id", "?") if isinstance(body, dict) else "?"
    except Exception:
        return "?"


def describe_platform_error(e: Exception) -> str:
    """把平台调用异常分类成可排查 tag（拼进 log / 异常消息）。"""
    if isinstance(e, requests.ConnectTimeout):
        return f"ConnectTimeout (平台网络不通/宕机): {e}"
    if isinstance(e, requests.ReadTimeout):
        return f"ReadTimeout (推理超时，建议 async_mode=True 或加大 timeout): {e}"
    if isinstance(e, requests.ConnectionError):
        return f"ConnectionError: {e}"
    if isinstance(e, requests.HTTPError):
        resp = getattr(e, "response", None)
        status = resp.status_code if resp is not None else "?"
        error_id = _extract_error_id(resp) if resp is not None else "?"
        return f"HTTPError status={status} error_id={error_id}: {e}"
    if isinstance(e, TimeoutError):
        return f"PollTimeout (异步轮询超时): {e}"
    return f"{type(e).__name__}: {e}"


class TSPlatformClient:
    """ts-platform 推理平台客户端。"""

    def __init__(
        self,
        base_url: str = "http://localhost:8100",
        *,
        api_key: str | None = None,
        timeout: int = 600,
        connect_timeout: int = 10,
        session: requests.Session | None = None,
    ) -> None:
        """base_url 如 http://localhost:8100；timeout=读超时(秒)；connect_timeout=连接超时(秒)。"""
        self.base_url = base_url.rstrip("/") + "/api/v1"
        # requests 接受 (connect, read) tuple：connect 短 → 宕机快速感知；read 长 → 真实推理可能几分钟
        self.timeout: tuple[int, int] = (connect_timeout, timeout)
        self.session = session or requests.Session()
        self.token: str | None = api_key

    # ---- 鉴权 ---------------------------------------------------------------
    def use_api_key(self, api_key: str) -> None:
        if not api_key:
            raise ValueError("api_key is required")
        self.token = api_key

    def login(self, username: str = "admin", password: str = "admin123") -> dict[str, Any]:
        data = self._post("/auth/login", {"username": username, "password": password})
        self.token = str(data["access_token"])
        return data

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    # ---- 元信息 / 健康 ------------------------------------------------------
    def list_methods(self) -> dict[str, Any]:
        return self._get("/inference/methods", read_timeout=10)

    def health(self) -> dict[str, Any]:
        """连通性烟测：优先 /health，回退 /inference/methods（带鉴权）。"""
        try:
            return self._get("/health", read_timeout=10)
        except TSPlatformError:
            methods = self.list_methods()
            return {"status": "ok", "methods": methods}

    # ---- 推理（IoTDB / 测点路径）-------------------------------------------
    def infer(
        self,
        *,
        method: str,
        points: list[dict[str, Any]],
        data_source_id: int | None = None,
        options: dict[str, Any] | None = None,
        response_format: dict | None = None,
        inference_mode: str | None = None,
        model_name: str | None = None,
        external_task_id: str | None = None,
        callback_url: str | None = None,
        async_mode: bool = True,
        poll_interval: float = 2.0,
        poll_timeout: float = 600.0,
    ) -> dict[str, Any]:
        options = self._with_method_config(
            options, response_format=response_format,
            inference_mode=inference_mode, model_name=model_name,
        )
        payload = self._build_payload(
            method=method, points=points, data_source_id=data_source_id,
            options=options, external_task_id=external_task_id, callback_url=callback_url,
        )
        if async_mode:
            return self._submit_and_poll("/inference", payload, poll_interval, poll_timeout)
        return self._post("/inference", payload)

    # ---- 推理（inline 数据，benchmark 主路径）------------------------------
    def _prepare_data_payload(
        self,
        *,
        method: str,
        point_name: str,
        values: list[float],
        timestamps: list[str],
        options: dict[str, Any] | None = None,
        response_format: dict | None = None,
        inference_mode: str | None = None,
        model_name: str | None = None,
        external_task_id: str | None = None,
    ) -> dict[str, Any]:
        """校验等长 + 注入 method_config + 组 with-data payload（infer_with_data / submit_with_data 共用）。"""
        if len(values) != len(timestamps):
            raise ValueError("values and timestamps must have the same length")
        return self._build_data_payload(
            method=method, point_name=point_name, values=values, timestamps=timestamps,
            options=self._with_method_config(
                options, response_format=response_format,
                inference_mode=inference_mode, model_name=model_name,
            ),
            external_task_id=external_task_id,
        )

    def infer_with_data(
        self,
        *,
        method: str,
        point_name: str,
        values: list[float],
        timestamps: list[str],
        options: dict[str, Any] | None = None,
        response_format: dict | None = None,
        inference_mode: str | None = None,
        model_name: str | None = None,
        external_task_id: str | None = None,
        async_mode: bool = True,
        poll_interval: float = 2.0,
        poll_timeout: float = 600.0,
    ) -> dict[str, Any]:
        payload = self._prepare_data_payload(
            method=method, point_name=point_name, values=values, timestamps=timestamps,
            options=options, response_format=response_format,
            inference_mode=inference_mode, model_name=model_name, external_task_id=external_task_id,
        )
        if async_mode:
            return self._submit_and_poll("/inference/with-data", payload, poll_interval, poll_timeout)
        return self._post("/inference/with-data", payload)

    def submit_with_data(
        self,
        *,
        method: str,
        point_name: str,
        values: list[float],
        timestamps: list[str],
        options: dict[str, Any] | None = None,
        response_format: dict | None = None,
        inference_mode: str | None = None,
        model_name: str | None = None,
        external_task_id: str | None = None,
    ) -> str:
        """只提交异步任务，返回 run_id（配合 poll_result 实现并行 / fire-and-forget）。"""
        payload = self._prepare_data_payload(
            method=method, point_name=point_name, values=values, timestamps=timestamps,
            options=options, response_format=response_format,
            inference_mode=inference_mode, model_name=model_name, external_task_id=external_task_id,
        )
        data = self._post("/inference/with-data?async=true", payload, read_timeout=30)
        run_id = data.get("run_id", "")
        if not run_id:
            raise TSPlatformError(f"async submit 未返回 run_id: {data}")
        return run_id

    def poll_result(self, run_id: str, poll_interval: float = 2.0, poll_timeout: float = 600.0) -> dict[str, Any]:
        """轮询异步结果至 completed/failed/partial_success 或超时。

        容错：前 3 次 404 容忍（DB 同步竞态）；轮询中网络瞬时错误不立刻放弃。
        """
        t0 = time.monotonic()
        tick = -1
        while True:
            tick += 1
            elapsed = time.monotonic() - t0
            if elapsed > poll_timeout:
                raise TimeoutError(
                    f"Poll timeout ({poll_timeout}s) for run_id={run_id}; "
                    f"可继续 GET /api/v1/inference/{run_id} 查询"
                )
            try:
                resp = self.session.get(
                    f"{self.base_url}/inference/{run_id}",
                    headers=self._headers(),
                    timeout=(self.timeout[0], 10),
                )
            except (requests.Timeout, requests.ConnectionError):
                # 轮询期网络波动不立刻失败，下次再试（超过 poll_timeout 才 raise）
                time.sleep(poll_interval)
                continue

            if resp.status_code == 200:
                result = resp.json()
                if result.get("status") in ("completed", "failed", "partial_success"):
                    return result
            elif resp.status_code == 404:
                if tick >= 3:
                    raise TSPlatformError(f"平台找不到 run_id={run_id}", status_code=404)
            # 其它状态：继续轮询
            time.sleep(poll_interval)

    def get_result(self, run_id: str) -> dict[str, Any]:
        return self._get(f"/inference/{run_id}")

    # ---- 结果归一化（平台响应 → ts-lab InferResult）------------------------
    @staticmethod
    def normalize_result(
        resp: dict[str, Any],
        *,
        point_name: str | None = None,
        timestamps: list[str] | None = None,
    ) -> dict[str, Any]:
        """把平台推理响应归一化成 ts-lab InferResult（见 techniques/types.InferResult）。

        - detected_anomalies：解析为 index `[start, end]` inclusive 区间。
          平台返回 `annotations`：若是 index 形（含 'interval'/'start'/'end'）直接用；
          若是时间戳形（'start_time'/'end_time'）且给了 timestamps，则映射回 index。
        - raw_text：取 `raw_model_output`/`raw_text`（依赖平台 A4，未就绪则 None）。
        """
        result = TSPlatformClient._select_point_result(resp, point_name)
        success = bool(result.get("success", resp.get("success", False)))
        raw_text = result.get("raw_model_output") or result.get("raw_text")

        detected = None
        if success:
            anns = result.get("annotations") or result.get("detected_anomalies") or []
            detected = TSPlatformClient._annotations_to_intervals(anns, timestamps)

        return {
            "success": success,
            "detected_anomalies": detected,
            "raw_text": raw_text,
            "error_code": result.get("error_code") or resp.get("error_code"),
            "error_message": result.get("error") or resp.get("error"),
            "latency_ms": result.get("latency_ms") or resp.get("latency_ms"),
        }

    @staticmethod
    def _select_point_result(resp: dict[str, Any], point_name: str | None) -> dict[str, Any]:
        results = resp.get("results")
        if not isinstance(results, list) or not results:
            return resp
        if point_name is not None:
            for r in results:
                if r.get("point_name") == point_name:
                    return r
        return results[0]

    @staticmethod
    def _annotations_to_intervals(
        annotations: list[dict], timestamps: list[str] | None
    ) -> list[dict[str, Any]]:
        """annotations → [{interval:[s,e] inclusive, type, reason}]。

        两种实证形态：index 区间（`interval`，raw 输出）/ 时间戳区间（`start_time`/`end_time`，平台
        annotations）。真实契约待平台 A1/A3 联调后收敛固定（见 docs/integration-sop.md）。
        """
        ts_index = {t: i for i, t in enumerate(timestamps)} if timestamps else {}
        out: list[dict[str, Any]] = []
        for a in annotations:
            if not isinstance(a, dict):
                continue
            if "interval" in a and isinstance(a["interval"], (list, tuple)) and len(a["interval"]) == 2:
                s, e = int(a["interval"][0]), int(a["interval"][1])
            elif "start_time" in a and "end_time" in a and ts_index:
                s = ts_index.get(a["start_time"])
                e = ts_index.get(a["end_time"])
                if s is None or e is None:
                    continue
            else:
                continue
            out.append({"interval": [s, e], "type": a.get("type", ""), "reason": a.get("reason", "")})
        return out

    # ---- 内部 HTTP ----------------------------------------------------------
    @staticmethod
    def _with_method_config(
        options: dict[str, Any] | None,
        *,
        response_format: dict | None = None,
        inference_mode: str | None = None,
        model_name: str | None = None,
        return_rendered_image: bool | None = None,
    ) -> dict[str, Any]:
        """把 response_format / inference_mode 等注入 options.method_config（平台 A1 透传约定）。"""
        opts = dict(options or {})
        if model_name:
            opts["model_name"] = model_name
        mc_updates = {
            k: v for k, v in (
                ("response_format", response_format),
                ("inference_mode", inference_mode),
                ("return_rendered_image", return_rendered_image),
            ) if v is not None
        }
        if mc_updates:
            mc = dict(opts.get("method_config") or {})
            mc.update(mc_updates)
            opts["method_config"] = mc
        return opts

    def _submit_and_poll(self, path: str, payload: dict, poll_interval: float, poll_timeout: float) -> dict:
        data = self._post(f"{path}?async=true", payload, read_timeout=30)
        run_id = data.get("run_id")
        if not run_id:
            return data  # 平台同步直返（无 run_id）
        return self.poll_result(run_id, poll_interval, poll_timeout)

    def _get(self, path: str, params: dict[str, Any] | None = None, *, read_timeout: int | None = None) -> dict[str, Any]:
        resp = self.session.get(
            f"{self.base_url}{path}", headers=self._headers(), params=params,
            timeout=(self.timeout[0], read_timeout) if read_timeout else self.timeout,
        )
        return self._handle(resp)

    def _post(self, path: str, payload: dict[str, Any], *, read_timeout: int | None = None) -> dict[str, Any]:
        resp = self.session.post(
            f"{self.base_url}{path}", headers=self._headers(), json=payload,
            timeout=(self.timeout[0], read_timeout) if read_timeout else self.timeout,
        )
        return self._handle(resp)

    @staticmethod
    def _handle(response: requests.Response) -> dict[str, Any]:
        if response.status_code >= 400:
            error_id = _extract_error_id(response)
            try:
                detail = response.json().get("detail", response.text[:500])
            except ValueError:
                detail = response.text[:500]
            raise TSPlatformError(
                f"HTTP {response.status_code} error_id={error_id}: {detail}",
                status_code=response.status_code, error_id=error_id,
            )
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
        payload: dict[str, Any] = {"method": method, "points": points, "options": options or {}}
        if data_source_id is not None:
            payload["data_source_id"] = data_source_id
        if external_task_id:
            payload["external_task_id"] = external_task_id
        if callback_url:
            payload["callback_url"] = callback_url
        return payload

    @staticmethod
    def _build_data_payload(
        *,
        method: str,
        point_name: str,
        values: list[float],
        timestamps: list[str],
        options: dict[str, Any] | None = None,
        external_task_id: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "method": method,
            "points": [{"point_name": point_name, "values": values, "timestamps": timestamps}],
            "options": options or {},
        }
        if external_task_id:
            payload["external_task_id"] = external_task_id
        return payload
