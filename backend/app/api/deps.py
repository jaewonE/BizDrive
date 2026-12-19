from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings
from app.errors import ApiError, forbidden

Role = Literal["EMPLOYEE", "ADMIN"]
TOKEN_TTL = timedelta(hours=12)
_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class User:
    id: UUID
    role: Role
    via_mcp: bool = False

    @property
    def is_admin(self) -> bool:
        return self.role == "ADMIN"

    @property
    def actor_type(self) -> str:
        return "MCP" if self.via_mcp else self.role


def issue_token(employee_id: UUID, role: Role, *, via_mcp: bool = False) -> tuple[str, datetime]:
    expires = datetime.now(UTC) + TOKEN_TTL
    claims = {"sub": str(employee_id), "role": role, "exp": expires, "via": "mcp" if via_mcp else "app"}
    token = jwt.encode(claims, get_settings().jwt_secret, "HS256")
    return token, expires


def current_user(cred: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> User:
    try:
        claims = jwt.decode(cred.credentials if cred else "", get_settings().jwt_secret, ["HS256"])
        return User(UUID(claims["sub"]), claims["role"], claims.get("via") == "mcp")
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise ApiError(401, "UNAUTHENTICATED", "사용자를 다시 선택해 주세요") from exc


def admin_user(user: Annotated[User, Depends(current_user)]) -> User:
    if not user.is_admin:
        raise forbidden("관리자만 할 수 있습니다")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
AdminUser = Annotated[User, Depends(admin_user)]
