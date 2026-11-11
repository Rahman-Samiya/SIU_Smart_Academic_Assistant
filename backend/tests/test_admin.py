"""Admin data management (CRUD, users, course assignment, enrollments, import, audit)."""
import io

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select

from app.models import AuditLog, Enrollment, StudentProfile, User
from helpers import ADMIN, STUDENT, TEACHER, auth, login

API = "/api/v1/admin"


@pytest.fixture()
def admin(client):
    return auth(client, ADMIN)


def ids_by(client, h, path, key, **params):
    r = client.get(f"{API}/{path}", headers=h, params={"page_size": 200, **params})
    assert r.status_code == 200, r.text
    return {item[key]: item for item in r.json()["items"]}


# --- Access ------------------------------------------------------------------------------------

@pytest.mark.parametrize("email", [TEACHER, STUDENT])
@pytest.mark.parametrize("method,path", [
    ("get", "/departments"), ("post", "/courses"), ("get", "/students"), ("patch", "/teachers/1"),
    ("get", "/offerings"), ("post", "/import/students"), ("get", "/audit-logs"),
])
def test_admin_routes_reject_other_roles(client, email, method, path):
    r = getattr(client, method)(f"{API}{path}", headers=auth(client, email), **({} if method == "get" else {"json": {}}))
    assert r.status_code == 403


# --- Academic CRUD ------------------------------------------------------------------------------

def test_department_crud_duplicates_and_in_use(client, admin):
    r = client.post(f"{API}/departments", headers=admin, json={"code": " bba ", "name": "Business Administration"})
    assert r.status_code == 201, r.text
    dept = r.json()
    assert dept["code"] == "BBA" and dept["batches"] == 0

    dup = client.post(f"{API}/departments", headers=admin, json={"code": "BBA", "name": "Again"})
    assert dup.status_code == 409 and dup.json()["detail"] == "A department with code BBA already exists."

    r = client.patch(f"{API}/departments/{dept['id']}", headers=admin, json={"name_bn": "বিবিএ"})
    assert r.json()["name_bn"] == "বিবিএ"

    cse = ids_by(client, admin, "departments", "code")["CSE"]
    r = client.delete(f"{API}/departments/{cse['id']}", headers=admin)
    assert r.status_code == 409 and "batches still use it" in r.json()["detail"]

    assert client.delete(f"{API}/departments/{dept['id']}", headers=admin).status_code == 204
    assert client.get(f"{API}/departments/{dept['id']}", headers=admin).status_code == 404


def test_batch_with_sections_and_section_rules(client, admin):
    cse = ids_by(client, admin, "departments", "code")["CSE"]
    r = client.post(f"{API}/batches", headers=admin,
                    json={"department_id": cse["id"], "code": "cse-56", "intake_year": 2026, "sections": ["a", "b", "A"]})
    assert r.status_code == 201, r.text
    batch = r.json()
    assert batch["code"] == "CSE-56" and [x["name"] for x in batch["sections"]] == ["A", "B"]

    dup = client.post(f"{API}/sections", headers=admin, json={"batch_id": batch["id"], "name": "B"})
    assert dup.status_code == 409
    sections = ids_by(client, admin, "sections", "label", batch_id=batch["id"])
    assert set(sections) == {"CSE-56 A", "CSE-56 B"}

    busy = ids_by(client, admin, "batches", "code")["CSE-52"]
    assert client.delete(f"{API}/batches/{busy['id']}", headers=admin).status_code == 409
    assert client.delete(f"{API}/batches/{batch['id']}", headers=admin).status_code == 204


def test_course_validation_lab_span(client, admin):
    cse = ids_by(client, admin, "departments", "code")["CSE"]
    base = {"department_id": cse["id"], "title": "Compiler Design", "credit": 3}
    r = client.post(f"{API}/courses", headers=admin, json={**base, "code": "cse-409", "lab_slot_span": 3})
    assert r.status_code == 201 and r.json()["lab_slot_span"] == 1  # theory is always 1 slot

    bad = client.post(f"{API}/courses", headers=admin,
                      json={**base, "code": "CSE-410", "course_type": "lab", "lab_slot_span": 1})
    assert bad.status_code == 422 and "2 or 3" in bad.json()["detail"]

    assert client.post(f"{API}/courses", headers=admin, json={**base, "code": "CSE-301"}).status_code == 409
    assert client.post(f"{API}/courses", headers=admin, json={**base, "code": "X", "credit": 9}).status_code == 422

    labs = client.get(f"{API}/courses", headers=admin, params={"course_type": "lab", "page_size": 100}).json()
    assert labs["total"] == 9
    found = client.get(f"{API}/courses", headers=admin, params={"q": "operating"}).json()
    assert {c["code"] for c in found["items"]} == {"CSE-301", "CSE-302"}


def test_room_rules(client, admin):
    ok = client.post(f"{API}/rooms", headers=admin,
                     json={"code": "601", "building": "Academic Building 1", "capacity": 40, "exam_capacity": 24})
    assert ok.status_code == 201
    too_many = client.patch(f"{API}/rooms/{ok.json()['id']}", headers=admin, json={"exam_capacity": 50})
    assert too_many.status_code == 422
    lab_exam = client.post(f"{API}/rooms", headers=admin, json={
        "code": "LAB-X", "building": "B2", "capacity": 30, "exam_capacity": 10, "room_type": "lab"})
    assert lab_exam.status_code == 422
    labs = client.get(f"{API}/rooms", headers=admin, params={"room_type": "lab"}).json()
    assert labs["total"] == 4


def test_only_one_current_semester(client, admin):
    r = client.post(f"{API}/semesters", headers=admin,
                    json={"name": "Spring 2027", "start_date": "2027-01-10", "end_date": "2027-05-30"})
    assert r.status_code == 201 and r.json()["is_current"] is False
    bad = client.patch(f"{API}/semesters/{r.json()['id']}", headers=admin, json={"end_date": "2026-12-01"})
    assert bad.status_code == 422
    items = ids_by(client, admin, "semesters", "name")
    assert items["Fall 2026"]["is_current"] and items["Fall 2026"]["offerings"] == 56
    assert client.delete(f"{API}/semesters/{items['Fall 2026']['id']}", headers=admin).status_code == 409
    assert client.delete(f"{API}/semesters/{r.json()['id']}", headers=admin).status_code == 204


# --- Users -------------------------------------------------------------------------------------

def test_create_teacher_default_password_and_deactivate(client, admin):
    cse = ids_by(client, admin, "departments", "code")["CSE"]
    r = client.post(f"{API}/teachers", headers=admin, json={
        "email": "Karim@SIU.edu.bd", "full_name": "Karim Uddin", "full_name_bn": "করিম উদ্দিন",
        "department_id": cse["id"], "employee_code": "siu-t-201", "designation": "Lecturer",
        "aliases": "Karim sir; করিম স্যার"})
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["email"] == "karim@siu.edu.bd" and t["aliases"] == ["Karim sir", "করিম স্যার"] and t["weekly_slots"] == 0
    assert login(client, "karim@siu.edu.bd", "SIU-T-201").status_code == 200  # default password = employee code

    dup = client.post(f"{API}/teachers", headers=admin, json={
        "email": "karim@siu.edu.bd", "full_name": "Other", "department_id": cse["id"],
        "employee_code": "SIU-T-202", "designation": "Lecturer"})
    assert dup.status_code == 409 and "already used" in dup.json()["detail"]

    assert client.patch(f"{API}/teachers/{t['id']}", headers=admin, json={"is_active": False}).json()["is_active"] is False
    assert login(client, "karim@siu.edu.bd", "SIU-T-201").status_code == 403

    rahim = ids_by(client, admin, "teachers", "email", q="rahim")["rahim@siu.edu.bd"]
    assert rahim["weekly_slots"] == 16 and rahim["sections"] == 6


def test_create_student_auto_enrolls_and_section_move(client, admin, session_factory):
    sections = ids_by(client, admin, "sections", "label")
    r = client.post(f"{API}/students", headers=admin, json={
        "full_name": "Sadia Islam", "student_no": "cse52081", "section_id": sections["CSE-52 A"]["id"], "roll_no": 81})
    assert r.status_code == 201, r.text
    st = r.json()
    assert st["email"] == "cse52081@student.siu.edu.bd" and st["courses"] == 7

    roll_taken = client.post(f"{API}/students", headers=admin, json={
        "full_name": "X Y", "student_no": "CSE52082", "section_id": sections["CSE-52 A"]["id"], "roll_no": 81})
    assert roll_taken.status_code == 409

    moved = client.patch(f"{API}/students/{st['id']}", headers=admin, json={"section_id": sections["CSE-52 B"]["id"]})
    assert moved.status_code == 200 and moved.json()["section_label"] == "CSE-52 B" and moved.json()["courses"] == 7
    with session_factory() as db:
        labels = {e.offering.section.label for e in db.scalars(select(Enrollment).where(Enrollment.student_id == st["id"]))}
    assert labels == {"CSE-52 B"}

    msg = client.post(f"{API}/users/{st['id']}/reset-password", headers=admin, json={}).json()["message"]
    assert "student ID" in msg
    assert login(client, "cse52081@student.siu.edu.bd", "CSE52081").status_code == 200

    filtered = client.get(f"{API}/students", headers=admin, params={"section_id": sections["CSE-52 B"]["id"]}).json()
    assert filtered["total"] == 41


# --- Course assignment & enrollment ------------------------------------------------------------

def test_assign_teacher_and_generate_offerings(client, admin):
    offerings = client.get(f"{API}/offerings", headers=admin, params={"batch_id": ids_by(
        client, admin, "batches", "code")["CSE-52"]["id"]}).json()
    assert len(offerings) == 14
    o = next(x for x in offerings if x["course"]["code"] == "CSE-305" and x["section_label"] == "CSE-52 A")
    tasnim = ids_by(client, admin, "teachers", "email", q="tasnim")["tasnim@siu.edu.bd"]
    r = client.patch(f"{API}/offerings/{o['id']}", headers=admin, json={"teacher_id": tasnim["id"]})
    assert r.status_code == 200 and r.json()["teacher"]["full_name"] == "Tasnim Chowdhury"
    assert client.patch(f"{API}/offerings/{o['id']}", headers=admin, json={"teacher_id": None}).json()["teacher"] is None
    unassigned = client.get(f"{API}/offerings", headers=admin, params={"unassigned": True}).json()
    assert [x["id"] for x in unassigned] == [o["id"]]

    load = {x["full_name"]: x for x in client.get(f"{API}/teacher-load", headers=admin).json()}
    assert load["Abdur Rahim"]["weekly_slots"] == 16

    cse = ids_by(client, admin, "departments", "code")["CSE"]
    course = client.post(f"{API}/courses", headers=admin, json={
        "department_id": cse["id"], "code": "CSE-309", "title": "Theory of Computation", "credit": 3}).json()
    batch = ids_by(client, admin, "batches", "code")["CSE-52"]
    gen = client.post(f"{API}/offerings/generate", headers=admin,
                      json={"semester_id": o["semester_id"], "batch_id": batch["id"], "course_ids": [course["id"]]})
    assert gen.json()["created"] == 2 and gen.json()["enrolled"] >= 80
    again = client.post(f"{API}/offerings/generate", headers=admin,
                        json={"semester_id": o["semester_id"], "batch_id": batch["id"], "course_ids": [course["id"]]})
    assert again.json() == {"created": 0, "skipped": 2, "enrolled": 0}


def test_retake_enrollment_rules(client, admin, session_factory):
    eee = client.get(f"{API}/offerings", headers=admin, params={"q": ""}).json()
    target = next(x for x in eee if x["course"]["code"] == "EEE-203" and x["section_label"] == "EEE-32 A")

    r = client.post(f"{API}/offerings/{target['id']}/enrollments", headers=admin, json={"student_no": "eee30010"})
    assert r.status_code == 201 and r.json()["enroll_type"] == "retake"
    dup = client.post(f"{API}/offerings/{target['id']}/enrollments", headers=admin, json={"student_no": "EEE30010"})
    assert dup.status_code == 409
    already = client.post(f"{API}/offerings/{target['id']}/enrollments", headers=admin, json={"student_no": "EEE30003"})
    assert already.status_code == 409 and "EEE-32 B" in already.json()["detail"]  # seeded retake in section B
    assert client.post(f"{API}/offerings/{target['id']}/enrollments", headers=admin,
                       json={"student_no": "NOPE1"}).status_code == 404

    roster = client.get(f"{API}/offerings/{target['id']}/enrollments", headers=admin).json()
    assert len(roster) == 41 and roster[-1]["student_no"] == "EEE30010"
    with session_factory() as db:
        assert db.scalar(select(StudentProfile.is_irregular).where(StudentProfile.student_no == "EEE30010"))

    assert client.delete(f"{API}/enrollments/{r.json()['id']}", headers=admin).status_code == 204
    with session_factory() as db:
        assert not db.scalar(select(StudentProfile.is_irregular).where(StudentProfile.student_no == "EEE30010"))


# --- Bulk import --------------------------------------------------------------------------------

def _csv(text: str) -> dict:
    return {"file": ("data.csv", io.BytesIO(text.encode("utf-8-sig")), "text/csv")}


def test_template_download(client, admin):
    r = client.get(f"{API}/import/students/template", headers=admin)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.content.decode("utf-8-sig").splitlines()[0].startswith("student_no,full_name,batch,section,roll_no")


def test_import_students_dry_run_then_commit(client, admin, session_factory):
    csv_text = ("Student No,Full Name,Batch,Section,Roll No,Full Name BN\n"
                "CSE54090,Tanvir Ahmed,CSE-54,A,90,তানভীর আহমেদ\n"
                "cse54091,Mim Akter,cse-54,b,91,\n")
    dry = client.post(f"{API}/import/students", headers=admin, files=_csv(csv_text)).json()
    assert dry == {"kind": "students", "dry_run": True, "total_rows": 2, "created": 2, "updated": 0,
                   "errors": [], "committed": False}
    with session_factory() as db:
        assert db.scalar(select(func.count()).where(StudentProfile.student_no == "CSE54090")) == 0

    done = client.post(f"{API}/import/students", headers=admin, params={"dry_run": False}, files=_csv(csv_text)).json()
    assert done["committed"] and done["created"] == 2
    assert login(client, "cse54090@student.siu.edu.bd", "CSE54090").status_code == 200
    with session_factory() as db:
        u = db.scalar(select(User).where(User.email == "cse54090@student.siu.edu.bd"))
        assert u.full_name_bn == "তানভীর আহমেদ"
        assert db.scalar(select(func.count()).where(Enrollment.student_id == u.id)) == 8  # CSE-54 courses

    # Same file again updates instead of duplicating.
    again = client.post(f"{API}/import/students", headers=admin, params={"dry_run": False}, files=_csv(csv_text)).json()
    assert again["created"] == 0 and again["updated"] == 2


def test_import_with_errors_saves_nothing(client, admin, session_factory):
    csv_text = ("student_no,full_name,batch,section,roll_no\n"
                "CSE54095,Good Row,CSE-54,A,95\n"
                "CSE54096,Bad Section,CSE-54,Z,96\n"
                "CSE54095,Duplicate In File,CSE-54,A,97\n"
                "CSE54098,,CSE-54,A,98\n")
    r = client.post(f"{API}/import/students", headers=admin, params={"dry_run": False}, files=_csv(csv_text)).json()
    assert r["committed"] is False
    assert [e["row"] for e in r["errors"]] == [3, 4, 5]
    assert "Unknown section 'CSE-54 Z'" in r["errors"][0]["message"]
    with session_factory() as db:
        assert db.scalar(select(func.count()).where(StudentProfile.student_no == "CSE54095")) == 0


def test_import_courses_from_excel_and_missing_columns(client, admin):
    wb = Workbook()
    ws = wb.active
    ws.append(["code", "title", "department", "credit", "course_type", "weekly_classes", "lab_slot_span", "is_core"])
    ws.append(["CSE-411", "Machine Learning", "CSE", 3, "theory", 3, None, "yes"])
    ws.append(["CSE-412", "Machine Learning Lab", "cse", 1.5, "lab", 1, 3, "no"])
    buf = io.BytesIO()
    wb.save(buf)
    files = {"file": ("courses.xlsx", buf.getvalue(),
                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    r = client.post(f"{API}/import/courses", headers=admin, params={"dry_run": False}, files=files).json()
    assert r["committed"] and r["created"] == 2, r
    lab = ids_by(client, admin, "courses", "code", q="CSE-412")["CSE-412"]
    assert lab["lab_slot_span"] == 3 and lab["credit"] == 1.5

    bad = client.post(f"{API}/import/rooms", headers=admin, files=_csv("code,building\n701,B1\n"))
    assert bad.status_code == 422 and "capacity" in bad.json()["detail"]
    wrong_type = client.post(f"{API}/import/rooms", headers=admin,
                             files={"file": ("rooms.pdf", b"%PDF", "application/pdf")})
    assert wrong_type.status_code == 415


# --- Audit -----------------------------------------------------------------------------------

def test_changes_are_audited_with_before_and_after(client, admin, session_factory):
    rooms = ids_by(client, admin, "rooms", "code")
    client.patch(f"{API}/rooms/{rooms['401']['id']}", headers=admin, json={"capacity": 55})
    page = client.get(f"{API}/audit-logs", headers=admin, params={"entity_type": "room"}).json()
    entry = next(i for i in page["items"] if i["action"] == "update" and i["entity_id"] == rooms["401"]["id"])
    assert entry["before"] == {"capacity": 50} and entry["after"] == {"capacity": 55}
    assert entry["actor_name"] == "SIU Academic Office" and entry["summary"] is None or entry["summary"] == "401"

    imports = client.get(f"{API}/audit-logs", headers=admin, params={"action": "import"}).json()
    assert imports["total"] >= 2 and imports["items"][0]["summary"]
    facets = client.get(f"{API}/audit-logs/facets", headers=admin).json()
    assert {"room", "students", "teacher"} <= set(facets["entity_types"])

    # Failed requests leave no audit row.
    with session_factory() as db:
        before = db.scalar(select(func.count()).select_from(AuditLog))
    client.post(f"{API}/departments", headers=admin, json={"code": "CSE", "name": "Duplicate"})
    with session_factory() as db:
        assert db.scalar(select(func.count()).select_from(AuditLog)) == before
