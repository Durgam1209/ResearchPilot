from fastapi import APIRouter, Depends

from app.api.routes.agents import router as agents_router
from app.api.routes.annotations import router as annotations_router
from app.api.routes.auth import router as auth_router
from app.api.routes.documents import router as documents_router
from app.api.routes.health import router as health_router
from app.api.routes.intelligence import router as intelligence_router
from app.api.routes.jobs import router as jobs_router
from app.api.routes.projects import router as projects_router
from app.api.routes.release2 import router as release2_router
from app.api.routes.release3 import router as release3_router
from app.api.routes.release4 import router as release4_router
from app.api.routes.search import router as search_router
from app.services.auth import enforce_optional_auth

_protected = [Depends(enforce_optional_auth)]

api_router = APIRouter(prefix="/api")
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(projects_router, dependencies=_protected)
api_router.include_router(documents_router, dependencies=_protected)
api_router.include_router(jobs_router, dependencies=_protected)
api_router.include_router(annotations_router, dependencies=_protected)
api_router.include_router(search_router, dependencies=_protected)
api_router.include_router(intelligence_router, dependencies=_protected)
api_router.include_router(release2_router, dependencies=_protected)
api_router.include_router(release3_router, dependencies=_protected)
api_router.include_router(release4_router, dependencies=_protected)
api_router.include_router(agents_router, dependencies=_protected)
