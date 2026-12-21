from functools import lru_cache

from app.adapters.local.queue import LocalQueue
from app.adapters.local.storage import LocalStorage
from app.config import get_settings
from app.ports import Queue, Storage


@lru_cache
def get_storage() -> Storage:
    return LocalStorage(get_settings())


@lru_cache
def get_queue() -> Queue:
    return LocalQueue()
