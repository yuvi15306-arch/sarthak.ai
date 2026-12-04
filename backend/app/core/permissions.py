from collections.abc import Callable
from enum import StrEnum
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.user import User


class UserRole(StrEnum):
    """Supported CA firm RBAC roles per product blueprint."""

    PARTNER = "partner"
    REVIEWER = "reviewer"
    PREPARER = "preparer"
    READ_ONLY = "read_only"


ROLE_PERMISSIONS: dict[str, set[str]] = {
    UserRole.PARTNER: {
        "view",
        "create_client",
        "upload_documents",
        "edit_extraction",
        "run_reconciliation",
        "approve_reject",
        "export_records",
        "manage_rules",
        "manage_firm",
    },
    UserRole.REVIEWER: {
        "view",
        "create_client",
        "upload_documents",
        "edit_extraction",
        "run_reconciliation",
        "approve_reject",
        "export_records",
        "manage_rules",
    },
    UserRole.PREPARER: {
        "view",
        "create_client",
        "upload_documents",
        "edit_extraction",
        "run_reconciliation",
    },
    UserRole.READ_ONLY: {
        "view",
    },
}

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve authenticated active user from Bearer token or query token (for file preview)."""
    token = credentials.credentials if credentials else request.query_params.get("token")
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
        )
    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
        ) from exc

    user_id = payload.get("sub")
    firm_id = payload.get("firm_id")
    if not user_id or not firm_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token payload.")

    user = db.get(User, user_id)
    if not user or user.status != "active" or user.firm_id != firm_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account unavailable.")
    return user


def require_permission(permission: str) -> Callable[[User], User]:
    """FastAPI dependency enforcing an RBAC capability on the current user."""

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        allowed = ROLE_PERMISSIONS.get(current_user.role, set())
        if permission not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role}' lacks permission '{permission}'.",
            )
        return current_user

    return _dependency
