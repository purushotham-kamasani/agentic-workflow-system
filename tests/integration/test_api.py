"""HTTP-level integration tests against the FastAPI app."""

from __future__ import annotations

import asyncio

import pytest


@pytest.mark.asyncio
async def test_healthcheck(api_client):
    response = await api_client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"


@pytest.mark.asyncio
async def test_root_endpoint(api_client):
    response = await api_client.get("/")
    assert response.status_code == 200
    assert response.json()["service"] == "agentic-workflow-system"


@pytest.mark.asyncio
async def test_list_workflow_registry(api_client):
    response = await api_client.get("/v1/workflows/registry/list")
    assert response.status_code == 200
    body = response.json()
    assert "extract-classify" in body
    assert "summarize" in body


@pytest.mark.asyncio
async def test_submit_workflow_returns_202(api_client, sample_input):
    response = await api_client.post(
        "/v1/workflows",
        json={"workflow_name": "extract-classify", "input_data": sample_input},
    )
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "pending"
    assert body["workflow_name"] == "extract-classify"
    assert "id" in body


@pytest.mark.asyncio
async def test_submit_then_fetch_workflow(api_client, sample_input):
    """Submit and poll until completion."""
    response = await api_client.post(
        "/v1/workflows",
        json={"workflow_name": "extract-classify", "input_data": sample_input},
    )
    run_id = response.json()["id"]

    # Poll for completion (BackgroundTasks runs after the response).
    final_status = None
    for _ in range(20):
        await asyncio.sleep(0.1)
        get_response = await api_client.get(f"/v1/workflows/{run_id}")
        assert get_response.status_code == 200
        body = get_response.json()
        if body["status"] in ("completed", "failed"):
            final_status = body["status"]
            break

    assert final_status == "completed", f"workflow did not complete: {final_status}"


@pytest.mark.asyncio
async def test_submit_unknown_workflow_returns_400(api_client):
    response = await api_client.post(
        "/v1/workflows",
        json={"workflow_name": "no-such-workflow", "input_data": {}},
    )
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_get_nonexistent_workflow_returns_404(api_client):
    import uuid

    response = await api_client.get(f"/v1/workflows/{uuid.uuid4()}")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_list_workflow_runs(api_client, sample_input):
    # Submit a couple of runs first.
    for _ in range(3):
        await api_client.post(
            "/v1/workflows",
            json={"workflow_name": "summarize", "input_data": sample_input},
        )

    response = await api_client.get("/v1/workflows?limit=10")
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    assert len(body) >= 3
