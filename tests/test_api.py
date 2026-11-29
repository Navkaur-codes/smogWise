"""HTTP API end to end with fixture air data and the mock AI (no network, no key)."""

import copy
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api import get_geocoder, load_sample_plan
from app.config import SAMPLE_PLAN_PATH, Settings, get_settings
from app.errors import SampleUnavailableError, UpstreamServiceError
from app.main import create_app, validation_message
from app.middleware import CACHE_API, CACHE_FONTS, CACHE_REVALIDATE, SECURITY_HEADERS, cache_control_for
from app.schemas import DISCLAIMER, GeocodeResult, PlanResponse
from tests.conftest import PLAN_BODY


def _body(**profile_changes: Any) -> dict[str, Any]:
    body = copy.deepcopy(PLAN_BODY)
    body["profile"].update(profile_changes)
    return body


def test_health_and_config(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}
    config = client.get("/api/config").json()
    assert config["llm_mode"] == "mock"
    assert "car_ev" in config["options"]["commute_mode"]
    assert config["options"]["language"] == ["en", "hi"]


def test_plan_end_to_end(client: TestClient) -> None:
    response = client.post("/api/plan", json=PLAN_BODY)
    assert response.status_code == 200
    plan = PlanResponse.model_validate(response.json())
    assert plan.is_mock and not plan.is_demo
    assert plan.location.latitude == 28.61  # rounded for privacy
    assert plan.aqi.category == "very_poor"
    assert plan.disclaimer == DISCLAIMER
    assert plan.urgent_note is None
    assert all(item.impacts for item in [*plan.routine, *plan.indoor, *plan.swaps])
    assert {"n95_outdoors", "run_purifier"} <= {item.action_id for item in [*plan.routine, *plan.indoor]}


def test_plan_responses_are_compressed(client: TestClient) -> None:
    response = client.post("/api/plan", json=PLAN_BODY, headers={"Accept-Encoding": "gzip"})
    assert response.headers["content-encoding"] == "gzip"


@pytest.mark.parametrize(
    ("body", "field"),
    [
        (_body(commute_km=500), "profile.commute_km"),
        (_body(commute_mode="jetpack"), "profile.commute_mode"),
        ({**PLAN_BODY, "location": {"latitude": 99, "longitude": 0}}, "location.latitude"),
        ({**PLAN_BODY, "role": "admin"}, "role"),
    ],
)
def test_invalid_plan_requests_name_the_field(client: TestClient, body: dict[str, Any], field: str) -> None:
    response = client.post("/api/plan", json=body)
    assert response.status_code == 400
    assert field in response.json()["detail"]


def test_validation_message_without_location() -> None:
    class Bare:
        def errors(self) -> list[dict[str, Any]]:
            return []

    assert validation_message(Bare()) == "Please check the details you entered."  # type: ignore[arg-type]


def test_plan_is_rate_limited(settings: Settings) -> None:
    strict = settings.model_copy(update={"plan_rate_limit_requests": 1})
    app = create_app(strict)
    app.dependency_overrides[get_settings] = lambda: strict
    with TestClient(app) as client:
        assert client.post("/api/plan", json=PLAN_BODY).status_code == 200
        limited = client.post("/api/plan", json=PLAN_BODY)
    assert limited.status_code == 429
    assert "wait" in limited.json()["detail"]


def test_live_ai_without_key_is_503_not_silent_mock(settings: Settings) -> None:
    live = settings.model_copy(update={"llm_mode": "groq", "groq_api_key": ""})
    app = create_app(live)
    app.dependency_overrides[get_settings] = lambda: live
    with TestClient(app) as client:
        response = client.post("/api/plan", json=PLAN_BODY)
    assert response.status_code == 503
    assert "API key" in response.json()["detail"]


class FakeGeocoder:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.queries: list[str] = []

    async def search(self, query: str) -> list[GeocodeResult]:
        self.queries.append(query)
        if self.error:
            raise self.error
        return [GeocodeResult(name="Pune", country="India", latitude=18.52, longitude=73.86)]


def test_geocode_normalises_query(client: TestClient) -> None:
    fake = FakeGeocoder()
    client.app.dependency_overrides[get_geocoder] = lambda: fake
    response = client.get("/api/geocode", params={"q": "  pune  "})
    assert response.status_code == 200
    assert response.json()[0]["name"] == "Pune"
    assert fake.queries == ["pune"]


@pytest.mark.parametrize("query", ["", "a", "x" * 81])
def test_geocode_rejects_bad_length(client: TestClient, query: str) -> None:
    client.app.dependency_overrides[get_geocoder] = lambda: FakeGeocoder()
    response = client.get("/api/geocode", params={"q": query})
    assert response.status_code == 400
    assert "characters" in response.json()["detail"]


def test_geocode_upstream_failure_is_503(client: TestClient) -> None:
    client.app.dependency_overrides[get_geocoder] = lambda: FakeGeocoder(UpstreamServiceError("down"))
    response = client.get("/api/geocode", params={"q": "Delhi"})
    assert (response.status_code, response.json()) == (503, {"detail": "down"})


def test_sample_plan_is_demo(client: TestClient) -> None:
    plan = PlanResponse.model_validate(client.get("/api/plan/sample").json())
    assert plan.is_demo
    assert plan.routine


def test_sample_plan_missing_is_503(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    load_sample_plan.cache_clear()
    monkeypatch.setattr("app.api.SAMPLE_PLAN_PATH", tmp_path / "missing.json")
    try:
        with pytest.raises(SampleUnavailableError):
            load_sample_plan()
    finally:
        load_sample_plan.cache_clear()
    assert SAMPLE_PLAN_PATH.exists()


def test_unexpected_errors_are_generic(settings: Settings) -> None:
    app = create_app(settings)

    def boom() -> None:
        raise RuntimeError("secret internals")

    app.add_api_route("/api/boom", boom)
    app.router.routes.insert(0, app.router.routes.pop())  # before the static mount
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/boom")
    assert response.status_code == 500
    assert "secret" not in response.text


def test_security_headers_on_every_response(client: TestClient) -> None:
    for response in (client.get("/api/health"), client.get("/api/geocode", params={"q": ""})):
        for header, value in SECURITY_HEADERS.items():
            assert response.headers[header] == value


@pytest.mark.parametrize(
    ("headers", "status"),
    [({"content-length": "abc"}, 400), ({"content-length": "999999"}, 413)],
)
def test_body_size_guard(client: TestClient, headers: dict[str, str], status: int) -> None:
    response = client.post("/api/plan", content=b"{}", headers=headers)
    assert response.status_code == status


def test_body_without_length_is_411() -> None:
    from app.middleware import body_size_error

    response = body_size_error(None, 100)
    assert response is not None and response.status_code == 411
    assert body_size_error("50", 100) is None


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/api/plan", CACHE_API),
        ("/fonts/inter-latin-400-normal.woff2", CACHE_FONTS),
        ("/js/main.js", CACHE_REVALIDATE),
        ("/", CACHE_REVALIDATE),
    ],
)
def test_cache_control_by_path(path: str, expected: str) -> None:
    assert cache_control_for(path) == expected


def test_cache_headers_on_responses(client: TestClient) -> None:
    assert client.get("/api/health").headers["cache-control"] == CACHE_API
    assert client.get("/fonts/inter-latin-400-normal.woff2").headers["cache-control"] == CACHE_FONTS
    styles = client.get("/styles.css")
    assert styles.headers["cache-control"] == CACHE_REVALIDATE
    assert "etag" in styles.headers  # lets the browser revalidate cheaply


def test_forged_forwarded_for_cannot_dodge_the_limit(settings: Settings) -> None:
    strict = settings.model_copy(update={"geocode_rate_limit_requests": 2, "client_ip_header": "cf-connecting-ip"})
    app = create_app(strict)
    app.dependency_overrides[get_settings] = lambda: strict
    app.dependency_overrides[get_geocoder] = lambda: FakeGeocoder()
    real_ip = {"cf-connecting-ip": "203.0.113.7"}
    with TestClient(app) as client:
        for forged in ("1.1.1.1", "2.2.2.2"):
            assert (
                client.get(
                    "/api/geocode", params={"q": "Pune"}, headers={**real_ip, "x-forwarded-for": forged}
                ).status_code
                == 200
            )
        blocked = client.get("/api/geocode", params={"q": "Pune"}, headers={**real_ip, "x-forwarded-for": "3.3.3.3"})
        other_visitor = client.get("/api/geocode", params={"q": "Pune"}, headers={"cf-connecting-ip": "198.51.100.9"})
    assert blocked.status_code == 429
    assert other_visitor.status_code == 200
