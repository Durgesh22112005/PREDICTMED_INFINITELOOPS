"""Versioned API router."""

from fastapi import APIRouter

from app.api.v1.endpoints import agents, auth, health, intelligence, lab_results, monitoring, patients, review, users

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(patients.router)
api_router.include_router(lab_results.router)
api_router.include_router(intelligence.router)
api_router.include_router(agents.router)
api_router.include_router(review.router)
api_router.include_router(monitoring.router)
