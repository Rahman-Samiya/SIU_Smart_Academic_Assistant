"""Admin API: every route here requires the admin role."""
from fastapi import APIRouter

from app.api.v1.admin import (
    academic, audit, dashboard, exams, imports, knowledge, offerings, reports, routines, users,
)

router = APIRouter(prefix="/admin")
router.include_router(dashboard.router)
router.include_router(academic.router)
router.include_router(users.router)
router.include_router(offerings.router)
router.include_router(imports.router)
router.include_router(routines.router)
router.include_router(exams.router)
router.include_router(knowledge.router)
router.include_router(reports.router)
router.include_router(audit.router)
