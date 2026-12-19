"""2차 판독: OpenAI Responses API (terra). 부르기 직전마다 한도를 확인하고, 시간 제한 15초, 재시도 1회."""
import base64
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from app.config import get_settings
from app.contracts import Attempt

URL = "https://api.openai.com/v1/responses"
TIMEOUT_S = 15.0
PRICE_IN, PRICE_OUT = 1.0 / 1_000_000, 5.0 / 1_000_000  # USD / 토큰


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

    def attempts(self, model: str, outcome: Literal["ACCEPTED", "REJECTED"] = "REJECTED",
                 reason: str | None = None, value_km: int | None = None,
                 raw: dict[str, Any] | None = None) -> list[Attempt]:
        """호출마다 한 건. 성공한 마지막 호출에 판정(outcome 등)을 싣는다."""
        out = [
            Attempt("VLM", model, "ERROR", c.latency_ms, c.error, cost_usd=c.cost_usd) for c in self.calls
            if c.error
        ]
        if self.status == "ok":
            c = self.calls[-1]
            out.append(Attempt("VLM", model, outcome, c.latency_ms, reason, value_km, raw or {}, c.cost_usd))
        elif self.status in ("disabled", "limit"):
            out.append(Attempt("VLM", model, "ERROR", 0, self.status.upper()))
        return out


class TerraClient:
    def __init__(self, api_key: str, model: str, transport: httpx.BaseTransport | None = None) -> None:
        self.model = model
        self._http = httpx.Client(
            transport=transport, timeout=httpx.Timeout(TIMEOUT_S), headers={"Authorization": f"Bearer {api_key}"}
        )

    def extract(self, jpeg: bytes, prompt: str, schema_name: str, schema: dict[str, Any],
                allowed: Callable[[], bool]) -> Run:
        run = Run("error")
        for _ in range(2):
            if not allowed():
                run.status = "limit"
                return run
            started = time.monotonic()
            try:
                data, cost = self._post(jpeg, prompt, schema_name, schema)
            except _Retry as e:
                run.calls.append(Call(_ms(started), 0.0, str(e)))
                continue
            except _Fatal as e:
                run.calls.append(Call(_ms(started), 0.0, str(e)))
                return run
            run.calls.append(Call(_ms(started), cost))
            run.status, run.data = "ok", data
            return run
        return run

    def _post(self, jpeg: bytes, prompt: str, name: str, schema: dict[str, Any]) -> tuple[dict[str, Any], float]:
        body = {
            "model": self.model,
            "store": False,
            "reasoning": {"effort": "low"},
            "input": [{"role": "user", "content": [
                {"type": "input_text", "text": prompt},
                {"type": "input_image", "image_url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()},
            ]}],
            "text": {"format": {"type": "json_schema", "name": name, "strict": True, "schema": schema}},
        }
        try:
            r = self._http.post(URL, json=body)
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
            text = next(
                c["text"] for o in payload["output"] if o.get("type") == "message"
                for c in o["content"] if c.get("type") == "output_text"
            )
            data = json.loads(text)
            usage = payload.get("usage") or {}
            cost = usage.get("input_tokens", 0) * PRICE_IN + usage.get("output_tokens", 0) * PRICE_OUT
        except (ValueError, KeyError, StopIteration, TypeError):
            raise _Retry("bad_response") from None
        if not isinstance(data, dict):
            raise _Retry("bad_response")
        return data, cost


class _Retry(Exception):
    pass


class _Fatal(Exception):
    pass


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


_UNSET = object()
_client: Any = _UNSET


def get_client() -> TerraClient | None:
    """꺼져 있거나 키가 없으면 None."""
    global _client
    if _client is _UNSET:
        s = get_settings()
        _client = TerraClient(s.openai_api_key, s.vlm_model) if s.vlm_enabled and s.openai_api_key else None
    return _client


def set_client(client: TerraClient | None | object = _UNSET) -> None:
    """시험용. 인자 없이 부르면 설정에서 다시 만든다."""
    global _client
    _client = client


def run_terra(jpeg: bytes, prompt: str, schema_name: str, schema: dict[str, Any],
              allowed: Callable[[], bool]) -> tuple[Run, str]:
    client = get_client()
    if client is None:
        return Run("disabled"), get_settings().vlm_model
    return client.extract(jpeg, prompt, schema_name, schema, allowed), client.model
