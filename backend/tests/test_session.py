from fastapi.testclient import TestClient

from app.adapters.rest.external import RestMasterData
from app.api.deps import issue_token
from app.config import get_settings
from app.db import transaction
from app.main import app
from app.sync import sync_people_and_projects


def test_session_and_error_shape():
    sync_people_and_projects(RestMasterData(get_settings()))
    with transaction() as conn:
        emp = conn.execute("SELECT id FROM employee WHERE active LIMIT 1").fetchone()["id"]
    client = TestClient(app)
    r = client.post("/v1/session", json={"role": "ADMIN", "employee_id": str(emp)})
    assert r.status_code == 201 and r.json()["employee"]["id"] == str(emp)
    bad = client.post("/v1/session", json={"role": "BOSS", "employee_id": str(emp)})
    assert bad.status_code == 422 and bad.json()["code"] == "VALIDATION"
    assert issue_token(emp, "EMPLOYEE")[0] != r.json()["token"]
