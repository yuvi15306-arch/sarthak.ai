from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import get_current_user, require_permission
from app.core.security import create_access_token, hash_password, verify_password
from app.models.firm import Firm
from app.models.user import User
from app.schemas.auth import (
    FirmSettingsUpdate,
    FirmSummary,
    FirmUserCreate,
    LoginRequest,
    LoginResponse,
    UserSummary,
)
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/api", tags=["auth-and-firm"])


@router.post("/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> LoginResponse:
    user = db.scalar(select(User).where(User.email == payload.email.lower().strip()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    if user.status != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is inactive.")

    firm = db.get(Firm, user.firm_id)
    if not firm:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Firm workspace not found.")

    token = create_access_token(user_id=user.id, firm_id=firm.id, role=user.role, email=user.email)
    record_audit_event(
        db,
        firm_id=firm.id,
        user_id=user.id,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        metadata={"role": user.role},
    )
    db.commit()
    return LoginResponse(
        access_token=token,
        user=UserSummary.model_validate(user),
        firm=FirmSummary.model_validate(firm),
    )


@router.get("/auth/me", response_model=LoginResponse)
def get_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> LoginResponse:
    firm = db.get(Firm, current_user.firm_id)
    assert firm is not None
    token = create_access_token(
        user_id=current_user.id, firm_id=firm.id, role=current_user.role, email=current_user.email
    )
    return LoginResponse(
        access_token=token,
        user=UserSummary.model_validate(current_user),
        firm=FirmSummary.model_validate(firm),
    )


@router.get("/firm", response_model=FirmSummary)
def get_firm(current_user: User = Depends(require_permission("view")), db: Session = Depends(get_db)) -> FirmSummary:
    firm = db.get(Firm, current_user.firm_id)
    if not firm:
        raise HTTPException(status_code=404, detail="Firm not found.")
    return FirmSummary.model_validate(firm)


@router.patch("/firm/settings", response_model=FirmSummary)
def update_firm_settings(
    payload: FirmSettingsUpdate,
    current_user: User = Depends(require_permission("manage_firm")),
    db: Session = Depends(get_db),
) -> FirmSummary:
    firm = db.get(Firm, current_user.firm_id)
    if not firm:
        raise HTTPException(status_code=404, detail="Firm not found.")
    merged = dict(firm.settings or {})
    updates = payload.model_dump(exclude_none=True, exclude={"created_at"})
    merged.update(updates)
    firm.settings = merged
    record_audit_event(
        db,
        firm_id=firm.id,
        user_id=current_user.id,
        action="firm.settings_updated",
        entity_type="firm",
        entity_id=firm.id,
        metadata=updates,
    )
    db.commit()
    db.refresh(firm)
    return FirmSummary.model_validate(firm)


@router.get("/firm/users", response_model=list[UserSummary])
def list_firm_users(
    current_user: User = Depends(require_permission("view")),
    db: Session = Depends(get_db),
) -> list[UserSummary]:
    users = db.scalars(select(User).where(User.firm_id == current_user.firm_id).order_by(User.created_at)).all()
    return [UserSummary.model_validate(u) for u in users]


@router.post("/firm/users", response_model=UserSummary, status_code=201)
def create_firm_user(
    payload: FirmUserCreate,
    current_user: User = Depends(require_permission("manage_firm")),
    db: Session = Depends(get_db),
) -> UserSummary:
    email = payload.email.lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Email is already registered.")
    user = User(
        firm_id=current_user.firm_id,
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        status="active",
    )
    db.add(user)
    db.flush()
    record_audit_event(
        db,
        firm_id=current_user.firm_id,
        user_id=current_user.id,
        action="firm.user_created",
        entity_type="user",
        entity_id=user.id,
        metadata={"role": user.role, "email": user.email},
    )
    db.commit()
    db.refresh(user)
    return UserSummary.model_validate(user)
