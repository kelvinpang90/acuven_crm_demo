from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, computed_field

from app.demo_accounts import is_demo_account as _is_demo_account


class UserResponse(BaseModel):
    id: str
    name: str
    email: EmailStr
    role: str
    avatar_url: Optional[str] = None
    language: str = "zh"
    manager_id: Optional[str] = None
    is_active: bool = True
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}

    # Lets the account page show the demo notice instead of the form.
    @computed_field
    @property
    def is_demo_account(self) -> bool:
        return _is_demo_account(self.email)


class UserCreate(BaseModel):
    name: str
    email: EmailStr
    password: str
    role: str = "sales"
    language: str = "zh"
    manager_id: Optional[str] = None


class UserUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[EmailStr] = None
    role: Optional[str] = None
    language: Optional[str] = None
    manager_id: Optional[str] = None
    is_active: Optional[bool] = None


class LanguageUpdate(BaseModel):
    language: str
