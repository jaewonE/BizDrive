import os

# 모든 시험이 .env의 실제 ERP 대신 external_mock만 쓰도록 앱 import 전에 덮어쓴다.
os.environ["ERP_API_URL"] = ""
os.environ["ERP_API_KEY"] = ""
os.environ["KAKAO_REST_API_KEY"] = ""
os.environ["LLM_BASE_URL"] = ""
os.environ["LLM_API_KEY"] = ""

import pytest

from app.config import get_settings

get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _force_mock_erp(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ERP_API_URL", "")
    monkeypatch.setenv("ERP_API_KEY", "")
    get_settings.cache_clear()
