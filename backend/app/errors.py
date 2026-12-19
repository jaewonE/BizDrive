class ApiError(Exception):
    """계약의 Error 형식으로 나가는 오류. extra는 최상위에 펼친다(예: conflicts)."""

    def __init__(self, status: int, code: str, message: str, details: dict | None = None, **extra: object) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.details, self.extra = status, code, message, details, extra

    def body(self) -> dict:
        out: dict = {"code": self.code, "message": self.message, **self.extra}
        if self.details is not None:
            out["details"] = self.details
        return out


def forbidden(message: str = "권한이 없습니다") -> ApiError:
    return ApiError(403, "FORBIDDEN", message)


def not_found(message: str = "찾을 수 없습니다") -> ApiError:
    return ApiError(404, "NOT_FOUND", message)


def version_conflict() -> ApiError:
    return ApiError(409, "VERSION_CONFLICT", "다른 사람이 먼저 바꿨습니다. 최신 내용을 확인하세요")
