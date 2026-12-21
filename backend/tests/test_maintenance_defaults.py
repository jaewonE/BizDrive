import uuid
from uuid import NAMESPACE_URL, uuid5

from app.db import transaction
from app.store.maintenance_defaults import ensure_policy, fill_missing, maker_of


def test_maker_keywords():
    assert maker_of("2024 카니발") == "KIA"
    assert maker_of("그랜저 하이브리드") == "HYUNDAI"
    assert maker_of("GV80") == "GENESIS"
    assert maker_of("토레스") == "KGM"
    assert maker_of("알 수 없는 차") is None


def _rows(c, model):
    return {r["kind"]: r["interval_km"] for r in c.execute(
        "SELECT kind, interval_km FROM maintenance_policy WHERE model = %s", (model,)).fetchall()}


def test_default_policy_only_when_missing_and_audited():
    model = f"카니발 {uuid.uuid4().hex[:6]}"
    with transaction() as c:
        c.execute("INSERT INTO vehicle (kind, plate_no, model) VALUES ('CORPORATE', %s, %s)",
                  ("D" + uuid.uuid4().hex[:8], model))
        assert fill_missing(c) >= 1
        assert _rows(c, model) == {"ENGINE_OIL": 10000}
        log = c.execute("SELECT actor_type, after FROM audit_log WHERE entity = 'maintenance_policy' "
                        "AND entity_id = %s ORDER BY id DESC LIMIT 1", (uuid5(NAMESPACE_URL, f"maintenance_policy:{model}"),)).fetchone()
        assert log["actor_type"] == "SYSTEM" and log["after"] == {"ENGINE_OIL": 10000}
        c.execute("UPDATE maintenance_policy SET interval_km = 7000 WHERE model = %s AND kind = 'ENGINE_OIL'", (model,))
        assert ensure_policy(c, model) == {}
        assert _rows(c, model)["ENGINE_OIL"] == 7000


def test_unknown_or_unsourced_maker_gets_nothing():
    with transaction() as c:
        assert ensure_policy(c, f"토레스 {uuid.uuid4().hex[:6]}") == {}
        assert ensure_policy(c, f"미지의차 {uuid.uuid4().hex[:6]}") == {}
