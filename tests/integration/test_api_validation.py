"""End-to-end checks that bad requests get a clear 4xx instead of a 500."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _body(**parameters):
    return {"name": "validation", "candidates": [{"name": "c1", "parameters": parameters}]}


def test_malformed_adapters_returns_422_not_500():
    """Regression: before FlowPilot this raised an AttributeError and returned HTTP 500."""
    response = client.post("/api/v1/batches", json=_body(adapters=["ngspice"]))
    assert response.status_code == 422


def test_typo_in_stage_name_is_reported_instead_of_silently_ignored():
    response = client.post("/api/v1/batches", json=_body(adapters={"circut": "ngspice"}))
    assert response.status_code == 422
    assert "unknown stage" in response.text


def test_unknown_scheduler_is_422_and_names_the_field():
    body = _body()
    body["scheduler"] = "bogus"
    response = client.post("/api/v1/batches", json=body)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "scheduler"]


def test_invalid_requests_do_not_create_partial_batches():
    client.post("/api/v1/batches", json=_body(adapters=["ngspice"]))
    assert client.get("/api/v1/batches").json()["total"] == 0


def test_least_loaded_batch_is_accepted_and_scheduler_is_stored_lower_case():
    body = _body()
    body["scheduler"] = "Least_Loaded"
    response = client.post("/api/v1/batches", json=body)
    assert response.status_code == 201
    assert response.json()["scheduler"] == "least_loaded"


def test_worker_with_no_tools_is_rejected():
    response = client.post(
        "/api/v1/workers",
        json={"id": "w", "cpu_capacity": 1, "memory_mb": 512, "tools": []},
    )
    assert response.status_code == 422
