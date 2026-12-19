from functools import lru_cache

from app.config import get_settings
from app.ports import Queue, Storage


@lru_cache
def get_storage() -> Storage:
    s = get_settings()
    if s.adapters == "aws":
        from app.adapters.aws.storage import S3Storage
        return S3Storage(s)
    from app.adapters.local.storage import LocalStorage
    return LocalStorage(s)


@lru_cache
def get_queue() -> Queue:
    s = get_settings()
    if s.adapters == "aws":
        from app.adapters.aws.queue import SqsQueue
        return SqsQueue(s)
    from app.adapters.local.queue import LocalQueue
    return LocalQueue()
