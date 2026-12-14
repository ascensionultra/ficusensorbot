import logging
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path as ApiPath, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BeforeValidator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import DEFAULT_HISTORY_LIMIT, MAX_HISTORY_LIMIT, Settings
from app.domain import PlantNotFoundError, PlantState, ValidationError
from app.services.plant_service import PlantService
from app.web.schemas import EventResponse, HumidityInput, PlantResponse

logger = logging.getLogger(__name__)
STATIC_ROOT = Path(__file__).with_name("static")


def _parse_integer(value: str | int) -> int:
    if type(value) is int:
        return value
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal():
        raise ValueError("Ожидается целое число")
    return int(value)


UserId = Annotated[int, ApiPath(gt=0, le=2**63 - 1), BeforeValidator(_parse_integer)]
HistoryLimit = Annotated[int, Query(ge=1, le=MAX_HISTORY_LIMIT), BeforeValidator(_parse_integer)]


def create_web_app(plant_service: PlantService, settings: Settings) -> FastAPI:
    app = FastAPI(title="Драматичный фикус", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.mount("/static", StaticFiles(directory=STATIC_ROOT), name="static")

    @app.exception_handler(PlantNotFoundError)
    async def not_found(request: Request, error: PlantNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(error)})

    @app.exception_handler(ValidationError)
    async def invalid(request: Request, error: ValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(error)})

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception) -> JSONResponse:
        logger.error("Ошибка панели (%s)", type(error).__name__)
        return JSONResponse(status_code=500, content={"detail": "Внутренняя ошибка сервера"})

    async def require_local_panel(request: Request) -> None:
        host = request.headers.get("host", "").lower()
        origin = request.headers.get("origin")
        allowed_hosts = {"127.0.0.1", "localhost"}
        allowed_hosts.update(f"{name}:{settings.port}" for name in tuple(allowed_hosts))
        if (
            host not in allowed_hosts
            or request.headers.get("x-local-panel") != "1"
            or (origin is not None and origin != f"http://{host}")
        ):
            raise HTTPException(status_code=403, detail="Действие доступно только из локальной панели")

    def plant_response(plant: PlantState) -> PlantResponse:
        return PlantResponse.from_plant(plant, plant_service.status(plant))

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC_ROOT / "index.html")

    @app.get("/api/plants")
    async def list_plants() -> list[PlantResponse]:
        return [plant_response(plant) for plant in await plant_service.list_plants()]

    @app.get("/api/plants/{user_id}")
    async def get_plant(user_id: UserId) -> PlantResponse:
        return plant_response(await plant_service.get_plant(user_id))

    @app.put("/api/plants/{user_id}/humidity", dependencies=[Depends(require_local_panel)])
    async def set_humidity(user_id: UserId, payload: HumidityInput) -> PlantResponse:
        return plant_response(await plant_service.set_humidity(user_id, payload.value))

    @app.post("/api/plants/{user_id}/water", dependencies=[Depends(require_local_panel)])
    async def water(user_id: UserId) -> PlantResponse:
        return plant_response(await plant_service.water(user_id))

    @app.post("/api/plants/{user_id}/dry", dependencies=[Depends(require_local_panel)])
    async def dry(user_id: UserId) -> PlantResponse:
        return plant_response(await plant_service.dry(user_id))

    @app.get("/api/plants/{user_id}/events")
    async def get_events(
        user_id: UserId, limit: HistoryLimit = DEFAULT_HISTORY_LIMIT,
    ) -> list[EventResponse]:
        return [EventResponse.from_event(event) for event in await plant_service.get_history(user_id, limit)]

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
