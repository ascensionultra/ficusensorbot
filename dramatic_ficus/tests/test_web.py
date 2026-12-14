from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio

from app.web.routes import create_web_app

pytestmark = pytest.mark.asyncio
PANEL_HEADERS = {"X-Local-Panel": "1"}
BASE = "/api/plants/1"


@pytest_asyncio.fixture
async def client(plants, settings):
    transport = httpx.ASGITransport(app=create_web_app(plants, settings), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
        yield client


async def test_walkthrough_and_no_private_fields(client, plants):
    assert (await client.get("/health")).json() == {"status": "ok"}
    assert (await client.get("/api/plants")).json() == []
    await plants.register_user(1, 999, "А", "anna")
    await plants.register_user(2, 998, "Б")
    response = await client.get("/api/plants")
    assert response.status_code == 200 and response.headers["content-type"] == "application/json"
    first, second = response.json()
    assert first["telegram_user_id"] == 1 and first["status"] == "healthy"
    assert first["updated_at"].endswith("Z")
    assert set(first) == {
        "telegram_user_id", "display_name", "username", "humidity", "drama_level",
        "status", "updated_at", "notification_enabled",
    }
    assert (await client.get(BASE)).json() == first
    response = await client.put(
        f"{BASE}/humidity", json={"value": 15},
        headers={**PANEL_HEADERS, "Origin": "http://127.0.0.1:8000"},
    )
    assert response.status_code == 200 and response.json()["status"] == "critical"
    assert (await client.post(f"{BASE}/water", headers=PANEL_HEADERS)).json()["humidity"] == 35
    assert (await client.post(f"{BASE}/dry", headers=PANEL_HEADERS)).json()["humidity"] == 15
    assert (await client.get("/api/plants/2")).json() == second
    history = await client.get(f"{BASE}/events?limit=2")
    assert history.status_code == 200
    assert [event["type"] for event in history.json()] == ["dried", "watered"]
    assert set(history.json()[0]) == {"id", "type", "old_value", "new_value", "message", "created_at"}
    assert len((await client.get(f"{BASE}/events")).json()) == 4


async def test_static_and_404s(client):
    page = await client.get("/")
    assert page.status_code == 200
    assert "Драматичный фикус" in page.text
    for filename in ("app.js", "style.css"):
        assert (await client.get(f"/static/{filename}")).status_code == 200
    endpoints = [
        ("GET", BASE, {}), ("GET", f"{BASE}/events", {}), ("POST", f"{BASE}/water", {}),
        ("POST", f"{BASE}/dry", {}), ("PUT", f"{BASE}/humidity", {"json": {"value": 25}}),
    ]
    for method, path, kwargs in endpoints:
        response = await client.request(method, path, headers=PANEL_HEADERS, **kwargs)
        assert response.status_code == 404 and response.json() == {"detail": "Растение не найдено"}


@pytest.mark.parametrize("value", [-1, 101, True, 12.0, "12", None, []])
async def test_strict_humidity(client, plants, value):
    await plants.register_user(1, 10, "А")
    assert (await client.put(f"{BASE}/humidity", json={"value": value}, headers=PANEL_HEADERS)).status_code == 422


async def test_invalid_json_and_boundaries(client, plants):
    await plants.register_user(1, 10, "А")
    response = await client.put(
        f"{BASE}/humidity", content="{", headers={**PANEL_HEADERS, "Content-Type": "application/json"},
    )
    assert response.status_code == 422
    for value in (0, 100):
        response = await client.put(f"{BASE}/humidity", json={"value": value}, headers=PANEL_HEADERS)
        assert response.status_code == 200 and response.json()["humidity"] == value
    for limit in ("0", "101", "1.0", "true", "%201", "%2B1"):
        assert (await client.get(f"{BASE}/events?limit={limit}")).status_code == 422
    assert (await client.get(f"{BASE}/events?limit=100")).status_code == 200
    for user_id in (0, -1, 2**63, "1.0", "1e0"):
        assert (await client.get(f"/api/plants/{user_id}")).status_code == 422


async def test_host_header_and_origin_protection(client, plants):
    await plants.register_user(1, 10, "А")
    assert (await client.post(f"{BASE}/dry")).status_code == 403
    for origin in ("https://example.test", "null", "http://localhost:8000", "http://127.0.0.1:9000"):
        response = await client.post(f"{BASE}/dry", headers={**PANEL_HEADERS, "Origin": origin})
        assert response.status_code == 403
    assert (await client.get("/health", headers={"Host": "example.test"})).status_code == 400
    assert (await client.post(
        f"{BASE}/dry", headers={**PANEL_HEADERS, "Host": "localhost:8000", "Origin": "http://localhost:8000"},
    )).status_code == 200
    assert (await plants.get_plant(1)).humidity == 40


async def test_generic_500(client, plants, monkeypatch):
    monkeypatch.setattr(plants, "list_plants", AsyncMock(side_effect=RuntimeError("private details")))
    response = await client.get("/api/plants")
    assert response.status_code == 500
    assert response.json() == {"detail": "Внутренняя ошибка сервера"}
