from pydantic import BaseModel, EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class ChangePasswordRequest(BaseModel):
    # Used as typed: no stripping and no length limits here, the rules live in
    # auth_service.change_password. Extra keys (a user id, say) are ignored.
    current_password: str
    new_password: str
