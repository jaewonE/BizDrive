import hashlib
import json
import logging
from urllib.parse import unquote_plus

from app.adapters import get_storage
from app.contracts import AnalysisContext
from app.db import transaction
from app.store import jobs


def run(jid, dlq):
    job = jobs.claim(jid, dlq)
    if not job:
        return
    ctx = AnalysisContext(jobs.vlm_allowed, job["previous"], job["limit"])
    try:
        data = get_storage().get(job["object_key"])
        if hashlib.sha256(data).hexdigest() != job["sha256"]:
            raise ValueError("사진이 일치하지 않습니다")
        if job["photo_id"]:
            from app.analysis.odometer import analyze_odometer

            result = analyze_odometer(data, ctx)
        else:
            from app.analysis.receipt import analyze_receipt

            result = analyze_receipt(data, ctx)
    except Exception as exc:  # noqa: BLE001 - 판독 실패는 직접 입력으로 이어진다
        logging.getLogger(__name__).error("판독 실패 %s %s", jid, type(exc).__name__)
        result = None
    jobs.complete_job(jid, job["run_token"], result)


def process(event, dlq=False):
    if event.get("Event") == "s3:TestEvent":
        return
    if "job_id" in event:
        run(event["job_id"], dlq)
    for record in event.get("Records", []):
        if "body" in record:
            queue = record.get("eventSourceARN", "").split(":")[-1].lower()
            process(json.loads(record["body"]), "dlq" in queue or "deadletter" in queue)
        elif "s3" in record and record.get("eventName", "ObjectCreated").startswith("ObjectCreated"):
            obj = record["s3"]["object"]
            with transaction() as c:
                jid = jobs.uploaded(c, unquote_plus(obj["key"]), obj.get("size"))
            if jid:
                run(jid, dlq)


def warm_up():
    """모델을 미리 올린다. 첫 사진이 30초 걸리는 것을 막으며 DB는 건드리지 않아 자동 멈춤을 방해하지 않는다."""
    import numpy as np

    from app.analysis.ocr import get_engine

    get_engine().read(np.full((320, 640, 3), 255, np.uint8))


def handler(event, context=None):
    if event.get("warmup"):
        warm_up()
        return {"warm": True}
    process(event)
    return {"batchItemFailures": []}
