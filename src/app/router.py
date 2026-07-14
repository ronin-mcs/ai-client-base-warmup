from fastapi import APIRouter

from app.routes import agents, campaigns, categories, jobs, notifications, offers, operator_tasks, whatsapp


api_router = APIRouter()

api_router.include_router(categories.router, prefix="/api/v1")
api_router.include_router(offers.router, prefix="/api/v1")
api_router.include_router(jobs.router, prefix="/api/v1")
api_router.include_router(agents.router, prefix="/api/v1")
api_router.include_router(campaigns.router, prefix="/api/v1")
api_router.include_router(notifications.router, prefix="/api/v1")
api_router.include_router(operator_tasks.router, prefix="/api/v1")
api_router.include_router(whatsapp.router)
