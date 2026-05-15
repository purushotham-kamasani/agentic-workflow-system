"""Aggregate router for all v1 endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import workflows

api_router = APIRouter()
api_router.include_router(workflows.router)
