from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    database_url: str = "postgresql://bizdrive@localhost:55432/bizdrive"
    # aws이면 DB_HOST/DB_USER로 접속하며 연결마다 IAM 토큰을 만든다
    db_auth: str = "url"  # url | iam
    db_host: str = ""
    db_user: str = "bizdrive_app"
    db_name: str = "bizdrive"
    db_ca_bundle: str = "system"

    jwt_secret: str = "local-only-secret-change-me-please-32b"
    adapters: str = "local"  # local | aws
    public_base_url: str = "http://localhost:8000"
    cors_origins: str = "http://localhost:5173,http://localhost:4173"
    local_dir: str = ".local"

    bucket: str = ""
    queue_url: str = ""
    aws_region: str = "ap-northeast-2"
    template_corporate_key: str = "templates/corporate-log.xlsx"
    template_personal_key: str = "templates/personal-expense.xlsx"

    openai_api_key: str = ""
    vlm_model: str = "gpt-6.1-terra"
    vlm_enabled: bool = True

    org_api_url: str = ""
    project_api_url: str = ""
    fleet_api_url: str = ""
    external_api_key: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
