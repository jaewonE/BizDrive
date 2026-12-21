"""차종에 정비 정책이 없을 때 제조사 공식 권장 주기로 채운다. 근거를 찾지 못한 값은 넣지 않는다."""

from uuid import NAMESPACE_URL, uuid5

import psycopg

from app.store import audit

# 제조사 공식 취급설명서의 정기 점검 표(통상 조건, 가솔린). 차종·엔진마다 값이 다르면 가장 짧은 값을 쓴다.
# 현대: 엔진오일 10,000km (GN7HEV 2026, NX4 2025 가솔린). 타이어 위치 교환은 표에 주기 숫자가 없어 비움.
#   https://ownersmanual.hyundai.com/full_webhelp/GN7HEV/2026/ko_KR/id6b219dd157c.html
#   https://ownersmanual.hyundai.com/full_webhelp/NX4/2025/ko_KR/id6b219dd157c.html
# 기아: 엔진오일 10,000km(RJ 3.3 T-GDi, KA4는 15,000km). 타이어는 위치 교환 주기만 있고 교체 주기가 아니라 비움.
#   https://ownersmanual.kia.com/full_webhelp/RJ/2026/ko_KR/topics/chapter8_4.html
#   https://ownersmanual.kia.com/full_webhelp/KA4/2026/ko_KR/topics/chapter8_4.html
# 제네시스: 엔진오일 10,000km. 타이어는 점검 항목뿐이라 비움.
#   https://ownersmanual.genesis.com/full_webhelp/JK/2025/en_GN/id23b0667ec95.html
# KG모빌리티, 쉐보레: 공식 자료에서 주기를 찾지 못해 비움.
RECOMMENDED: dict[str, dict[str, int]] = {
    "HYUNDAI": {"ENGINE_OIL": 10000},
    "KIA": {"ENGINE_OIL": 10000},
    "GENESIS": {"ENGINE_OIL": 10000},
    "KGM": {},
    "CHEVROLET": {},
}

# 차종은 자유 입력이라 모델명 키워드로 제조사를 정한다(웹 VehicleImage.tsx와 같은 표). 긴 키워드를 먼저 본다.
MAKER_KEYWORDS: list[tuple[str, str]] = [
    ("GV80", "GENESIS"), ("G90", "GENESIS"), ("G80", "GENESIS"), ("제네시스", "GENESIS"),
    ("카니발", "KIA"), ("K8", "KIA"), ("K5", "KIA"), ("쏘렌토", "KIA"), ("EV6", "KIA"), ("기아", "KIA"),
    ("아이오닉", "HYUNDAI"), ("그랜저", "HYUNDAI"), ("코나", "HYUNDAI"), ("스타리아", "HYUNDAI"),
    ("투싼", "HYUNDAI"), ("아반떼", "HYUNDAI"), ("싼타페", "HYUNDAI"), ("쏘나타", "HYUNDAI"),
    ("포터", "HYUNDAI"), ("현대", "HYUNDAI"),
    ("토레스", "KGM"), ("KG모빌리티", "KGM"),
    ("트레일블레이저", "CHEVROLET"), ("쉐보레", "CHEVROLET"),
]


def maker_of(model: str) -> str | None:
    name = model.upper()
    return next((maker for keyword, maker in MAKER_KEYWORDS if keyword.upper() in name), None)


def ensure_policy(conn: psycopg.Connection, model: str) -> dict[str, int]:
    """정책이 하나도 없는 차종에만 권장값을 넣는다. 넣은 항목을 돌려준다."""
    if conn.execute("SELECT 1 FROM maintenance_policy WHERE model = %s LIMIT 1", (model,)).fetchone():
        return {}
    items = RECOMMENDED.get(maker_of(model) or "", {})
    for kind, interval_km in items.items():
        conn.execute(
            "INSERT INTO maintenance_policy (model, kind, interval_km) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (model, kind, interval_km),
        )
    if items:
        audit.record(
            conn,
            actor_type="SYSTEM",
            actor_id=None,
            action="maintenance.policy",
            entity="maintenance_policy",
            entity_id=uuid5(NAMESPACE_URL, f"maintenance_policy:{model}"),
            before={},
            after=items,
        )
    return items


def fill_missing(conn: psycopg.Connection) -> int:
    models = conn.execute(
        "SELECT DISTINCT model FROM vehicle WHERE kind = 'CORPORATE' AND status = 'ACTIVE'"
    ).fetchall()
    return sum(1 for row in models if ensure_policy(conn, row["model"]))


if __name__ == "__main__":
    from app.db import transaction

    with transaction() as c:
        print(f"정비 정책 {fill_missing(c)}개 차종을 채웠습니다")
