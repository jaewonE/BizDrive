import hashlib
import logging

from app.adapters import get_queue, get_storage
from app.contracts import AnalysisContext
from app.db import transaction
from app.store import jobs


def run(jid):
    job = jobs.claim(jid)
    if not job:
        return
    ctx = AnalysisContext(jobs.vlm_allowed, job["previous"], job["limit"])
    crop_key = None
    try:
        data = get_storage().get(job["object_key"])
        if hashlib.sha256(data).hexdigest() != job["sha256"]:
            raise ValueError("사진이 일치하지 않습니다")
        if job["photo_id"]:
            from app.analysis.odometer import analyze_odometer

            result = analyze_odometer(data, ctx)
            if result.crop:
                key = f"crops/{job['photo_id']}-{jid}.jpg"
                try:
                    get_storage().put(key, result.crop, "image/jpeg")
                    crop_key = key
                except Exception as exc:  # noqa: BLE001 - 크롭 저장 실패가 판독 결과를 바꾸면 안 된다
                    logging.getLogger(__name__).warning("크롭 저장 실패 %s %s", jid, type(exc).__name__)
        else:
            from app.analysis.receipt import analyze_receipt

            result = analyze_receipt(data, ctx)
    except Exception as exc:  # noqa: BLE001 - 판독 실패는 직접 입력으로 이어진다
        logging.getLogger(__name__).error("판독 실패 %s %s", jid, type(exc).__name__)
        result = None
    jobs.complete_job(jid, job["run_token"], result, crop_key=crop_key)


def uploaded(key, size):
    with transaction() as c:
        jid = jobs.uploaded(c, key, size)
    if jid:
        run(jid)


def recover_pending():
    with transaction() as c:
        rows = c.execute(
            """UPDATE analysis_job SET status='QUEUED',run_token=NULL,lease_until=NULL
            WHERE status IN ('QUEUED','RUNNING') RETURNING id"""
        ).fetchall()
    for row in rows:
        get_queue().send(str(row["id"]))


def warm_up():
    """첫 사진의 판독 대기를 줄이기 위해 모델을 미리 올린다."""
    import numpy as np
    from PIL import Image

    from app.analysis.detector import get_detector
    from app.analysis.ocr import get_engine

    engine = get_engine()
    engine.read(np.full((320, 640, 3), 255, np.uint8))
    engine.read_crop(np.full((48, 160, 3), 255, np.uint8))
    det = get_detector()
    if det is not None:
        det.detect(Image.new("RGB", (640, 480), (255, 255, 255)))

