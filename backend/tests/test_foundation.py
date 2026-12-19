import hashlib

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters import get_storage
from app.adapters.rest.external import RestMasterData
from app.config import Settings, get_settings
from app.db import transaction
from app.main import app
from app.sync import import_corporate_vehicles, sync_people_and_projects


def test_health():
    assert TestClient(app).get("/v1/health").json() == {"status": "ok"}


def test_external_rest_is_synced_and_vehicles_are_not_overwritten():
    source = RestMasterData(get_settings())
    sync_people_and_projects(source)
    sync_people_and_projects(source)
    import_corporate_vehicles(source)
    assert import_corporate_vehicles(source) == 0
    with transaction() as conn:
        row = conn.execute("SELECT (SELECT count(*) FROM employee WHERE active) e, (SELECT count(*) FROM project) p, "
                           "(SELECT count(*) FROM vehicle WHERE kind='CORPORATE') v").fetchone()
    assert (row["e"], row["p"], row["v"]) == (10, 5, 15)


def test_unreachable_external_api_raises():
    with pytest.raises(httpx.HTTPError):
        RestMasterData(Settings(org_api_url="http://127.0.0.1:9")).employees()


def test_local_upload_rejects_wrong_bytes_and_overwrite():
    body, client = b"not-a-photo", TestClient(app)
    sha = hashlib.sha256(body).hexdigest()
    key = f"test/{sha}"
    path = get_storage()._path(key)
    path.unlink(missing_ok=True)
    put = get_storage().presign_put(key, "image/jpeg", len(body), sha)
    url = put.url.replace("http://localhost:8000", "")
    assert client.put(url, content=b"other", headers=put.headers).status_code == 400
    assert client.put(url, content=body, headers=put.headers).status_code == 200
    assert client.put(url, content=body, headers=put.headers).status_code == 412
    assert client.get(get_storage().presign_get(key).replace("http://localhost:8000", "")).content == body
    path.unlink()
