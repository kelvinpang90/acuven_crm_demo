from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

MIN_STEP = 1
MAX_STEP = 12

# The column sizes in models/project.py; longer text used to be a 500 on save
# (docs/won-deal-to-project.md 4.6).
CUSTOMER_NAME_MAX_LENGTH = 200
ADDRESS_MAX_LENGTH = 300
SERVICE_TYPE_MAX_LENGTH = 100
PROJECT_MANAGER_MAX_LENGTH = 100

# Step 12 needs the customer's score and signature, so only advance enters it.
FROM_DEAL_MAX_STEP = 11
FROM_DEAL_DEFAULT_STEP = 5


class ProjectCreate(BaseModel):
    customer_name: str = Field(max_length=CUSTOMER_NAME_MAX_LENGTH)
    address: str = Field("", max_length=ADDRESS_MAX_LENGTH)
    service_type: str = Field("", max_length=SERVICE_TYPE_MAX_LENGTH)
    project_manager: str = Field("", max_length=PROJECT_MANAGER_MAX_LENGTH)
    current_step: int = 1

    @field_validator("current_step")
    @classmethod
    def step_in_range(cls, v: int) -> int:
        if not (MIN_STEP <= v <= MAX_STEP):
            raise ValueError(f"current_step must be between {MIN_STEP} and {MAX_STEP}")
        return v


class ProjectUpdate(BaseModel):
    customer_name: Optional[str] = Field(None, max_length=CUSTOMER_NAME_MAX_LENGTH)
    address: Optional[str] = Field(None, max_length=ADDRESS_MAX_LENGTH)
    service_type: Optional[str] = Field(None, max_length=SERVICE_TYPE_MAX_LENGTH)
    project_manager: Optional[str] = Field(None, max_length=PROJECT_MANAGER_MAX_LENGTH)
    current_step: Optional[int] = None

    @field_validator("current_step")
    @classmethod
    def step_in_range(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and not (MIN_STEP <= v <= MAX_STEP):
            raise ValueError(f"current_step must be between {MIN_STEP} and {MAX_STEP}")
        return v


class ProjectFromDealCreate(BaseModel):
    """docs/won-deal-to-project.md 4.2: trimmed first, then checked."""

    customer_name: str = Field(min_length=1, max_length=CUSTOMER_NAME_MAX_LENGTH)
    address: str = Field("", max_length=ADDRESS_MAX_LENGTH)
    service_type: str = Field("", max_length=SERVICE_TYPE_MAX_LENGTH)
    project_manager: str = Field("", max_length=PROJECT_MANAGER_MAX_LENGTH)
    current_step: int = Field(FROM_DEAL_DEFAULT_STEP, ge=MIN_STEP, le=FROM_DEAL_MAX_STEP)

    @field_validator("customer_name", "address", "service_type", "project_manager", mode="before")
    @classmethod
    def strip_text(cls, v):
        # Anything but a string is left for the type check to refuse.
        return v.strip() if isinstance(v, str) else v


class ProjectAdvance(BaseModel):
    note: Optional[str] = None
    # Warranty confirmation: only required when this advance lands on step 12
    # (validated in the service layer, since that depends on the project's
    # current step, not just this request body).
    satisfaction_score: Optional[int] = None
    customer_feedback: Optional[str] = None
    signature_data: Optional[str] = None

    @field_validator("satisfaction_score")
    @classmethod
    def score_in_range(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and not (1 <= v <= 10):
            raise ValueError("satisfaction_score must be between 1 and 10")
        return v


class ProjectStepHistoryResponse(BaseModel):
    id: str
    project_id: str
    step_no: int
    entered_at: datetime
    updated_by: str
    note: Optional[str] = None
    photos: List[str] = []


class ProjectResponse(BaseModel):
    id: str
    customer_name: str
    address: str
    service_type: str
    project_manager: str
    current_step: int
    created_at: datetime
    last_updated_at: datetime
    satisfaction_score: Optional[int] = None
    customer_feedback: Optional[str] = None
    signature_data: Optional[str] = None
    signed_at: Optional[datetime] = None
    history: List[ProjectStepHistoryResponse] = []
