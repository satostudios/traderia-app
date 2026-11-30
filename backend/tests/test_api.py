import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, patch
from backend.main import app
from backend.api.auth import create_access_token


def auth_headers():
    token = create_access_token("admin")
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_read_root():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_health():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/health")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_get_dashboard_success():
    mock_report = {"pipeline_id": "test_id", "market_data": {}}
    with patch("backend.api.routes.get_cached_report", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_report
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/dashboard", headers=auth_headers())
    assert response.status_code == 200
    assert response.json()["pipeline_id"] == "test_id"


@pytest.mark.asyncio
async def test_get_dashboard_no_cache():
    with (
        patch("backend.api.routes.get_cached_report", new_callable=AsyncMock) as mock_get,
        patch("backend.api.routes.get_latest_report", new_callable=AsyncMock) as mock_db,
    ):
        mock_get.return_value = None
        mock_db.return_value = None
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/dashboard", headers=auth_headers())
    assert response.status_code == 503


@pytest.mark.asyncio
async def test_get_status():
    with patch("backend.api.routes.get_cached_report", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = {"pipeline_id": "123"}
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/status", headers=auth_headers())
    assert response.status_code == 200
    assert response.json()["status"] == "online"


@pytest.mark.asyncio
async def test_get_history_success():
    mock_history = [{"date": "2026-11-25", "summary": {}}]
    with patch("backend.api.routes.get_historical_reports", new_callable=AsyncMock) as mock_hist:
        mock_hist.return_value = mock_history
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/history?days=7", headers=auth_headers())
    assert response.status_code == 200
    assert response.json()["count"] == 1


@pytest.mark.asyncio
async def test_unauthenticated_returns_401():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/api/v1/dashboard")
    assert response.status_code == 401
