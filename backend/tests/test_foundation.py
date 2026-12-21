import hashlib

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters import get_storage
from app.adapters.rest.external import RestMasterData
from app.config import Settings, get_settings
from app.db import transaction
from app.main import app
from app.sync import import_corporate_vehicles, sync_employees


def test_health():
    assert TestClient(app).get("/v1/health").json() == {"status": "ok"}


def test_external_rest_is_synced_and_vehicles_are_not_overwritten():
    source = RestMasterData(get_settings())
    sync_employees(source)
    sync_employees(source)
    import_corporate_vehicles(source)
    assert import_corporate_vehicles(source) == 0
    with transaction() as conn:
        row = conn.execute(
            "SELECT (SELECT count(*) FROM employee WHERE active AND employee_no IS NOT NULL) e, "
            "(SELECT count(*) FROM vehicle WHERE kind='CORPORATE' AND plate_no LIKE '00가10%') v"
        ).fetchone()
    assert (row["e"], row["v"]) == (10, 15)


def test_unreachable_external_api_raises():
    with pytest.raises(httpx.HTTPError):
        RestMasterData(Settings(erp_api_url="http://127.0.0.1:9")).employees()


def test_local_upload_rejects_wrong_bytes_and_overwrite(monkeypatch, tmp_path):
    monkeypatch.setattr(get_storage(), "_root", tmp_path)
    monkeypatch.setattr("app.api.local_storage.dispatch_upload", lambda *_: None)
    body, client = b"not-a-photo", TestClient(app)
    sha = hashlib.sha256(body).hexdigest()
    key = f"originals/test/{sha}"
    path = get_storage()._path(key)
    path.unlink(missing_ok=True)
    put = get_storage().presign_put(key, "image/jpeg", len(body), sha)
    url = put.url
    assert client.put(url, content=b"other", headers=put.headers).status_code == 400
    assert client.put(url, content=body, headers=put.headers).status_code == 200
    assert client.put(url, content=body, headers=put.headers).status_code == 412
    response = client.get(get_storage().presign_get(key))
    assert response.content == body
    assert response.headers["Cache-Control"] == "private, max-age=3600"
    path.unlink()


def test_request_host_and_storage_namespace():
    from app.adapters.local.storage import request_base_url

    client = TestClient(app, base_url="http://example.local:8010")
    assert client.get("/v1/health").status_code == 200
    assert request_base_url.get() is None
    assert client.get("/v1/missing").json()["code"] == "NOT_FOUND"
    assert client.get("/_local/storage/templates/corporate-log.xlsx").status_code == 404
    assert client.put("/_local/storage/templates/x", content=b"x").status_code == 404
    assert client.put("/_local/storage/templates/x?size=1&sha256=x", content=b"x").status_code == 404
    assert client.get("/_local/storage/originals/%2e%2e/templates/x").status_code == 404
    assert client.get("/v1/health", headers={"Host": "example.local/path"}).status_code == 400
