"""개발용 큐. SQS 이벤트와 같은 모양으로 worker.handler를 별도 스레드에서 부른다."""
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus

log = logging.getLogger(__name__)
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="analyzer")


def sqs_event(body: dict, queue: str = "analyze") -> dict:
    return {"Records": [{"messageId": "local", "eventSource": "aws:sqs",
                         "eventSourceARN": f"arn:aws:sqs:local:0:{queue}", "body": json.dumps(body)}]}


def s3_notification(key: str, size: int) -> dict:
    return {"Records": [{"eventSource": "aws:s3", "eventName": "ObjectCreated:Put",
                         "s3": {"bucket": {"name": "local"}, "object": {"key": quote_plus(key, safe="/"), "size": size}}}]}


def _run(event: dict) -> None:
    try:
        from app.worker import handler
        handler(event, None)
    except Exception:
        log.exception("로컬 분석 실패")


def dispatch(body: dict) -> None:
    _pool.submit(_run, sqs_event(body))


class LocalQueue:
    def send(self, job_id: str) -> None:
        dispatch({"job_id": job_id})
