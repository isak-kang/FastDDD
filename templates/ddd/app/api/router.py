from fastapi import APIRouter

from app.api.health import router as health_router

api_router = APIRouter(prefix="/api")

api_router.include_router(health_router)

# Context routers. `uv run python -m tools.scaffold context <name>` adds the import above and a line below.
# fastddd:routers:start
# fastddd:routers:end
