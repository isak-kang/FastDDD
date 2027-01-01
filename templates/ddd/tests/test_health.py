from enum import Enum

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.shared.exceptions import DomainError
from app.shared.response.api_response import ApiResponse
from main import create_app


class SampleErrorCode(Enum):
    SAMPLE_PROVIDER_FAILED = (500, "SAMPLE_003", "Sample provider request failed.")


class SampleError(DomainError):
    """Stands in for a context error (app/contexts/{context}/domain/errors.py)."""


def test_health_returns_api_response() -> None:
    client = TestClient(create_app())

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": 200,
        "code": "COMMON_SUCCESS",
        "message": "",
        "data": {"status": "ok"},
    }
    # Server-side processing time header (shown in Swagger response headers).
    assert float(response.headers["X-Process-Time-Ms"]) >= 0.0


def test_domain_error_returns_api_error_response() -> None:
    app = create_app()

    @app.get("/raise-domain-error")
    async def raise_domain_error() -> None:
        raise SampleError(SampleErrorCode.SAMPLE_PROVIDER_FAILED)

    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/raise-domain-error")

    assert response.status_code == 500
    assert response.json() == {
        "status": 500,
        "code": "SAMPLE_003",
        "message": "Sample provider request failed.",
        "data": None,
    }


def test_unhandled_exception_returns_common_server_error() -> None:
    app = create_app()

    @app.get("/raise-unexpected")
    async def raise_unexpected() -> None:
        raise RuntimeError("boom")

    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/raise-unexpected")

    assert response.status_code == 500
    assert response.json() == {
        "status": 500,
        "code": "COMMON_INTERNAL_SERVER_ERROR",
        "message": "Internal server error.",
        "data": None,
    }


def test_unknown_route_returns_not_found_envelope() -> None:
    client = TestClient(create_app())

    response = client.get("/api/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {"status": 404, "code": "NOT_FOUND", "message": "Not Found", "data": None}


def test_wrong_method_returns_envelope_and_keeps_allow_header() -> None:
    client = TestClient(create_app())

    response = client.delete("/api/health")

    assert response.status_code == 405
    assert response.json()["code"] == "COMMON_REQUEST_ERROR"
    assert response.json()["data"] is None
    assert "GET" in response.headers["allow"]


def test_http_exception_detail_becomes_message() -> None:
    app = create_app()

    @app.get("/raise-forbidden")
    async def raise_forbidden() -> None:
        raise HTTPException(status_code=403, detail="No access to this resource.")

    response = TestClient(app).get("/raise-forbidden")

    assert response.status_code == 403
    assert response.json() == {
        "status": 403,
        "code": "FORBIDDEN",
        "message": "No access to this resource.",
        "data": None,
    }


def test_no_content_is_http_200_with_null_data() -> None:
    assert ApiResponse.no_content().to_dict() == {
        "status": 200,
        "code": "COMMON_NO_CONTENT",
        "message": "",
        "data": None,
    }
