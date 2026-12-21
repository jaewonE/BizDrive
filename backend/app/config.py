from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    database_url: str = "postgresql://bizdrive@localhost:55432/bizdrive"
    jwt_secret: str = "local-only-secret-change-me-please-32b"
    public_base_url: str = "http://localhost:8000"  # 요청 밖에서 주소를 만들 때만 쓴다
    cors_origins: str = "http://localhost:5173,http://localhost:4173"
    local_dir: str = ".local"
    web_dist: str = "../web/dist"
    template_corporate_key: str = "templates/corporate-log.xlsx"
    template_personal_key: str = "templates/personal-expense.xlsx"

    llm_base_url: str = ""  # OpenAI Chat Completions 형식 주소. 주소나 키가 비면 2차 판독을 끈다
    llm_api_key: str = ""
    vlm_model: str = "gpt-6.1-terra"
    vlm_reasoning_effort: str = "medium"
    vlm_concurrency: int = 4
    vlm_enabled: bool = True

    detector_dir: str = "models/odometer"  # best.onnx와 model_metadata.json

    kakao_rest_api_key: str = ""  # 비우면 지도 거리 비교를 하지 않는다

    erp_api_url: str = ""  # 비우면 임시 REST 서버(app/external_mock)를 쓴다
    erp_api_key: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
