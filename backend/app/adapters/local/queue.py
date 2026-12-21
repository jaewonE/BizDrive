import logging
from concurrent.futures import ThreadPoolExecutor

log = logging.getLogger(__name__)
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="analyzer")
# 계기판 사진이 몰려도 영수증은 기다리지 않게 따로 돌린다. 앱이 판독을 기다리고 있다.
_receipt_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="receipt")


def _run(fn, *args):
    try:
        fn(*args)
    except Exception:
        log.exception("로컬 분석 실패")


def dispatch_upload(key: str, size: int) -> None:
    from app.worker import uploaded

    pool = _receipt_pool if key.startswith("receipts/") else _pool
    pool.submit(_run, uploaded, key, size)


def dispatch(job_id: str) -> None:
    from app.worker import run

    _pool.submit(_run, run, job_id)


class LocalQueue:
    def send(self, job_id: str) -> None:
        dispatch(job_id)
