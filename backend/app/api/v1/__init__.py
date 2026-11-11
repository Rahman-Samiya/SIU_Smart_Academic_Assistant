"""Version 1 API router."""
from fastapi import APIRouter

from app.api.v1 import admin, attendance, auth, chat, exams_personal, me, notices, questions, student, teacher

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(me.router)
api_router.include_router(admin.router)
api_router.include_router(teacher.router)
api_router.include_router(exams_personal.teacher_router)
api_router.include_router(student.router)
api_router.include_router(exams_personal.student_router)
api_router.include_router(exams_personal.public_router)
api_router.include_router(questions.router)
api_router.include_router(chat.router)
api_router.include_router(attendance.teacher_router)
api_router.include_router(attendance.student_router)
api_router.include_router(notices.router)
