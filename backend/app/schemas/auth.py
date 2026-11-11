"""Auth request/response models."""
from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    # Plain str (not EmailStr): demo domains like siu.edu.bd are fine, and we
    # never reveal whether an address exists anyway.
    email: str = Field(min_length=3, max_length=190)
    password: str = Field(min_length=1, max_length=128)


class TeacherInfo(BaseModel):
    employee_code: str
    designation: str
    department_code: str
    department_name: str


class StudentInfo(BaseModel):
    student_no: str
    roll_no: int
    section: str  # "A"
    batch: str  # "CSE-52"
    department_code: str
    department_name: str
    is_irregular: bool


class MeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    full_name_bn: str | None
    role: str
    teacher: TeacherInfo | None = None
    student: StudentInfo | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds
    user: MeOut
