"""Create / update teacher and student accounts (used by the admin API and bulk import).

Initial password, when none is given: the employee code (teachers) or the
student number (students). Admins can reset it later.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Department, Role, Section, StudentProfile, TeacherProfile, User
from app.models.enums import RoleName
from app.schemas.admin import StudentIn, StudentPatch, TeacherIn, TeacherPatch
from app.services.auth_service import revoke_all
from app.services.enrollment import enroll_student_in_section, move_student_section
from app.services.errors import Conflict, NotFound

STUDENT_EMAIL_DOMAIN = "student.siu.edu.bd"

TEACHER_FIELDS = ["email", "full_name", "full_name_bn", "phone", "is_active", "department_id", "employee_code",
                  "designation", "aliases", "max_weekly_slots"]
STUDENT_FIELDS = ["email", "full_name", "full_name_bn", "phone", "is_active", "student_no", "section_id", "roll_no"]


def _role_id(db: Session, role: RoleName) -> int:
    rid = db.scalar(select(Role.id).where(Role.name == role.value))
    if rid is None:
        raise NotFound(f"Role '{role.value}' is missing. Run the seed script first.")
    return rid


def _email_free(db: Session, email: str, except_user_id: int | None = None) -> None:
    owner = db.scalar(select(User.id).where(User.email == email))
    if owner is not None and owner != except_user_id:
        raise Conflict(f"The email {email} is already used by another account.")


def teacher_snapshot(user: User) -> dict:
    tp = user.teacher_profile
    return {"email": user.email, "full_name": user.full_name, "full_name_bn": user.full_name_bn, "phone": user.phone,
            "is_active": user.is_active, "department_id": tp.department_id, "employee_code": tp.employee_code,
            "designation": tp.designation, "aliases": list(tp.aliases or []), "max_weekly_slots": tp.max_weekly_slots}


def student_snapshot(user: User) -> dict:
    sp = user.student_profile
    return {"email": user.email, "full_name": user.full_name, "full_name_bn": user.full_name_bn, "phone": user.phone,
            "is_active": user.is_active, "student_no": sp.student_no, "section_id": sp.section_id,
            "roll_no": sp.roll_no}


# --- Teachers -----------------------------------------------------------------------

def create_teacher(db: Session, data: TeacherIn, password_hash: str | None = None) -> User:
    if db.get(Department, data.department_id) is None:
        raise NotFound("Department not found.")
    _email_free(db, data.email)
    if db.scalar(select(TeacherProfile.user_id).where(TeacherProfile.employee_code == data.employee_code)):
        raise Conflict(f"Employee code {data.employee_code} is already used.")
    user = User(role_id=_role_id(db, RoleName.TEACHER), email=data.email, full_name=data.full_name,
                full_name_bn=data.full_name_bn, phone=data.phone,
                password_hash=password_hash or hash_password(data.password or data.employee_code))
    db.add(user)
    db.flush()
    db.add(TeacherProfile(user_id=user.id, department_id=data.department_id, employee_code=data.employee_code,
                          designation=data.designation, aliases=data.aliases,
                          max_weekly_slots=data.max_weekly_slots))
    db.flush()
    db.refresh(user)
    return user


def update_teacher(db: Session, user: User, patch: TeacherPatch) -> None:
    tp = user.teacher_profile
    data = patch.model_dump(exclude_unset=True)
    if "email" in data and data["email"]:
        _email_free(db, data["email"], user.id)
    if data.get("employee_code") and data["employee_code"] != tp.employee_code:
        if db.scalar(select(TeacherProfile.user_id).where(TeacherProfile.employee_code == data["employee_code"])):
            raise Conflict(f"Employee code {data['employee_code']} is already used.")
    if data.get("department_id") and db.get(Department, data["department_id"]) is None:
        raise NotFound("Department not found.")
    for key in ("email", "full_name", "full_name_bn", "phone", "is_active"):
        if key in data and (data[key] is not None or key in ("full_name_bn", "phone")):
            setattr(user, key, data[key])
    for key in ("department_id", "employee_code", "designation", "aliases", "max_weekly_slots"):
        if key in data and data[key] is not None:
            setattr(tp, key, data[key])
    if data.get("is_active") is False:
        revoke_all(db, user.id)  # sign out everywhere
    db.flush()


# --- Students -----------------------------------------------------------------------

def create_student(db: Session, data: StudentIn, password_hash: str | None = None) -> User:
    section = db.get(Section, data.section_id)
    if section is None:
        raise NotFound("Section not found.")
    email = data.email or f"{data.student_no.lower()}@{STUDENT_EMAIL_DOMAIN}"
    _email_free(db, email)
    if db.scalar(select(StudentProfile.user_id).where(StudentProfile.student_no == data.student_no)):
        raise Conflict(f"Student ID {data.student_no} already exists.")
    _roll_free(db, data.section_id, data.roll_no)
    user = User(role_id=_role_id(db, RoleName.STUDENT), email=email, full_name=data.full_name,
                full_name_bn=data.full_name_bn, phone=data.phone,
                password_hash=password_hash or hash_password(data.password or data.student_no))
    db.add(user)
    db.flush()
    sp = StudentProfile(user_id=user.id, student_no=data.student_no, section_id=data.section_id, roll_no=data.roll_no)
    db.add(sp)
    db.flush()
    _sync_section_count(db, {data.section_id})
    if data.enroll:
        enroll_student_in_section(db, sp)
    db.refresh(user)
    return user


def update_student(db: Session, user: User, patch: StudentPatch) -> None:
    sp = user.student_profile
    data = patch.model_dump(exclude_unset=True)
    if data.get("email"):
        _email_free(db, data["email"], user.id)
    if data.get("student_no") and data["student_no"] != sp.student_no:
        if db.scalar(select(StudentProfile.user_id).where(StudentProfile.student_no == data["student_no"])):
            raise Conflict(f"Student ID {data['student_no']} already exists.")
        sp.student_no = data["student_no"]
    new_section = data.get("section_id") or sp.section_id
    new_roll = data.get("roll_no") or sp.roll_no
    if (new_section, new_roll) != (sp.section_id, sp.roll_no):
        if db.get(Section, new_section) is None:
            raise NotFound("Section not found.")
        _roll_free(db, new_section, new_roll, except_user_id=user.id)
    for key in ("email", "full_name", "full_name_bn", "phone", "is_active"):
        if key in data and (data[key] is not None or key in ("full_name_bn", "phone")):
            setattr(user, key, data[key])
    sp.roll_no = new_roll
    if new_section != sp.section_id:
        old = sp.section_id
        move_student_section(db, sp, new_section)
        _sync_section_count(db, {old, new_section})
    if data.get("is_active") is False:
        revoke_all(db, user.id)
    db.flush()


def _roll_free(db: Session, section_id: int, roll_no: int, except_user_id: int | None = None) -> None:
    owner = db.scalar(select(StudentProfile.user_id).where(
        StudentProfile.section_id == section_id, StudentProfile.roll_no == roll_no))
    if owner is not None and owner != except_user_id:
        raise Conflict(f"Roll {roll_no} is already taken in this section.")


def _sync_section_count(db: Session, section_ids: set[int]) -> None:
    from sqlalchemy import func
    for sid in section_ids:
        section = db.get(Section, sid)
        if section is not None:
            section.student_count = db.scalar(
                select(func.count()).select_from(StudentProfile).where(StudentProfile.section_id == sid)) or 0


def reset_password(db: Session, user: User, password: str | None) -> str:
    """Returns a description of the new password for the admin (never the password itself)."""
    if password:
        user.password_hash = hash_password(password)
        described = "the password you entered"
    elif user.student_profile:
        user.password_hash = hash_password(user.student_profile.student_no)
        described = "the student ID"
    elif user.teacher_profile:
        user.password_hash = hash_password(user.teacher_profile.employee_code)
        described = "the employee code"
    else:
        raise Conflict("Enter a new password for this account.")
    revoke_all(db, user.id)
    db.flush()
    return described
