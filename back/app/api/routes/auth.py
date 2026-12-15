import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, SecretStr, field_validator
from sqlalchemy.orm import Session

from app.api.catalog_dependencies import get_password_change_user
from app.api.dependencies import get_authenticate_user_use_case, get_database_session
from app.domain.entities.roles import UserRole
from app.domain.entities.user import AuthenticatedUser
from app.infrastructure.database.models import Usuario
from app.infrastructure.database.security import hash_password, verify_password
from app.infrastructure.security import create_access_token
from app.use_cases.authentication import (
    AutenticarUsuarioUseCase,
    InvalidCredentialsError,
)
router = APIRouter(prefix="/api/auth", tags=["autenticación"])


class LoginRequest(BaseModel):
    email: str
    password: SecretStr


class LoginResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user_id: int
    rol: str
    role: UserRole
    redirect_to: str | None = None
    must_change_password: bool = False


class ChangePasswordRequest(BaseModel):
    new_password: SecretStr

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, value: SecretStr) -> SecretStr:
        password = value.get_secret_value()
        if (
            len(password) < 12
            or len(password) > 128
            or re.search(r"[a-z]", password) is None
            or re.search(r"[A-Z]", password) is None
            or re.search(r"[0-9]", password) is None
        ):
            raise ValueError(
                "La contraseña debe tener entre 12 y 128 caracteres, una mayúscula, "
                "una minúscula y un número."
            )
        return value


@router.post(
    "/login",
    response_model=LoginResponse,
    response_model_exclude_none=True,
)
def login(
    credentials: LoginRequest,
    use_case: AutenticarUsuarioUseCase = Depends(get_authenticate_user_use_case),
) -> LoginResponse:
    try:
        user = use_case.execute(
            email=credentials.email,
            password=credentials.password.get_secret_value(),
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email o contraseña inválidos.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    redirect_to = "/cambiar-contrasena" if user.must_change_password else (
        "/paciente/dashboard" if user.role is UserRole.PATIENT else None
    )
    return LoginResponse(
        access_token=create_access_token(user),
        rol=user.role.display_name,
        role=user.role,
        user_id=user.id,
        must_change_password=user.must_change_password,
        redirect_to=redirect_to,
    )


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: ChangePasswordRequest,
    actor: AuthenticatedUser = Depends(get_password_change_user),
    session: Session = Depends(get_database_session),
) -> Response:
    account = session.get(Usuario, actor.id)
    if account is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    if not account.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La contraseña inicial ya fue cambiada.",
        )
    if verify_password(body.new_password.get_secret_value(), account.password_hash):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Elegí una contraseña distinta de la temporal.",
        )
    account.password_hash = hash_password(body.new_password.get_secret_value())
    account.must_change_password = False
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
