"""2차 판독: OpenAI Chat Completions 호환 VLM.

호출 직전마다 하루 한도를 확인하고, vlm_concurrency 크기의 세마포어로 동시 호출 수를 제한한다.
reasoning_effort는 설정값을 보내고, temperature는 effort가 none일 때만 보낸다.
시간 제한 connect 5초 / 나머지 60초, 재시도 1회(3초 대기), 연결 실패는 재시도하지 않는다.
"""
import base64
import json
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from app.config import get_settings
from app.contracts import Attempt

CONNECT_TIMEOUT_S = 5.0
READ_TIMEOUT_S = 60.0
RETRY_WAIT_S = 3.0
IMAGE_SIDE = 1600

_SEM_LOCK = threading.Lock()
_SEM: threading.Semaphore | None = None
_SEM_LIMIT = 0
_FENCE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL | re.IGNORECASE)


def _get_semaphore() -> threading.Semaphore:
    global _SEM, _SEM_LIMIT
    limit = max(1, get_settings().vlm_concurrency)
    with _SEM_LOCK:
        if _SEM is None or _SEM_LIMIT != limit:
            _SEM = threading.Semaphore(limit)
            _SEM_LIMIT = limit
        return _SEM


@dataclass(frozen=True)
class Call:
    latency_ms: int
    cost_usd: float = 0.0
    error: str | None = None


@dataclass
class Run:
    status: Literal["ok", "disabled", "limit", "error"]
    data: dict[str, Any] | None = None
    calls: list[Call] = field(default_factory=list)

    def attempts(
        self,
        model: str,
        outcome: Literal["ACCEPTED", "REJECTED"] = "REJECTED",
        reason: str | None = None,
        value_km: int | None = None,
        raw: dict[str, Any] | None = None,
    ) -> list[Attempt]:
        """호출마다 한 건. 성공한 마지막 호출에 판정(outcome 등)을 싣는다."""
        out = [
            Attempt("VLM", model, "ERROR", c.latency_ms, c.error, cost_usd=c.cost_usd)
            for c in self.calls
            if c.error
        ]
        if self.status == "ok":
            c = self.calls[-1]
            out.append(Attempt("VLM", model, outcome, c.latency_ms, reason, value_km, raw or {}, c.cost_usd))
        elif self.status in ("disabled", "limit"):
            out.append(Attempt("VLM", model, "ERROR", 0, self.status.upper()))
        return out


def _parse_json(text: str) -> dict[str, Any]:
    s = text.strip()
    m = _FENCE.match(s)
    if m:
        s = m.group(1).strip()
    data = json.loads(s)
    if not isinstance(data, dict):
        raise TypeError("not an object")
    return data


def _sleep(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)


class LlmClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self._http = httpx.Client(
            transport=transport,
            timeout=httpx.Timeout(READ_TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
            headers={"Authorization": f"Bearer {api_key}"},
        )

    def extract(
        self,
        jpeg: bytes,
        prompt: str,
        schema_name: str,
        schema: dict[str, Any],
        allowed: Callable[[], bool],
    ) -> Run:
        run = Run("error")
        for attempt in range(2):
            if not allowed():
                run.status = "limit"
                return run
            if attempt > 0:
                _sleep(RETRY_WAIT_S)
            started = time.monotonic()
            try:
                data = self._post(jpeg, prompt, schema_name, schema)
            except _Retry as e:
                run.calls.append(Call(_ms(started), 0.0, str(e)))
                continue
            except _Fatal as e:
                run.calls.append(Call(_ms(started), 0.0, str(e)))
                return run
            run.calls.append(Call(_ms(started), 0.0))
            run.status, run.data = "ok", data
            return run
        return run

    def _post(self, jpeg: bytes, prompt: str, name: str, schema: dict[str, Any]) -> dict[str, Any]:
        effort = get_settings().vlm_reasoning_effort.strip()
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()},
                        },
                    ],
                }
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": name, "strict": True, "schema": schema},
            },
        }
        if effort:
            body["reasoning_effort"] = effort
        if effort.lower() == "none":
            body["temperature"] = 0
        try:
            with _get_semaphore():
                r = self._http.post(self.url, json=body)
        except httpx.ConnectTimeout:
            raise _Fatal("connect_timeout") from None
        except httpx.ConnectError:
            raise _Fatal("connect_error") from None
        except httpx.TimeoutException:
            raise _Retry("timeout") from None
        except httpx.HTTPError as e:
            raise _Retry(type(e).__name__) from None
        if r.status_code == 429 or r.status_code >= 500:
            raise _Retry(f"http_{r.status_code}")
        if r.status_code != 200:
            raise _Fatal(f"http_{r.status_code}")
        try:
            payload = r.json()
            content = payload["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise TypeError("content is not str")
            return _parse_json(content)
        except (ValueError, KeyError, IndexError, TypeError):
            raise _Retry("bad_response") from None


class _Retry(Exception):
    pass


class _Fatal(Exception):
    pass


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


_UNSET = object()
_client: Any = _UNSET


def get_client() -> LlmClient | None:
    """꺼져 있거나 주소·키가 비면 None."""
    global _client
    if _client is _UNSET:
        s = get_settings()
        base = s.llm_base_url.strip()
        key = s.llm_api_key.strip()
        _client = LlmClient(base, key, s.vlm_model) if s.vlm_enabled and base and key else None
    return _client


def set_client(client: LlmClient | None | object = _UNSET) -> None:
    """시험용. 인자 없이 부르면 설정에서 다시 만든다."""
    global _client
    _client = client


def run_vlm(
    jpeg: bytes,
    prompt: str,
    schema_name: str,
    schema: dict[str, Any],
    allowed: Callable[[], bool],
) -> tuple[Run, str]:
    client = get_client()
    if client is None:
        return Run("disabled"), get_settings().vlm_model
    return client.extract(jpeg, prompt, schema_name, schema, allowed), client.model
