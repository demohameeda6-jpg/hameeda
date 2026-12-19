import abc
import threading

from ..config import ModelSpec
from ..types import ChatRequest, ChatResult


class Provider(abc.ABC):
    def __init__(self, spec: ModelSpec):
        self.spec = spec
        self._sem = threading.BoundedSemaphore(max(1, spec.max_concurrency))

    @abc.abstractmethod
    def chat(self, request: ChatRequest) -> ChatResult:
        raise NotImplementedError

    def health(self) -> dict:
        return {"model": self.spec.name, "ok": True}

    def acquire(self, timeout: float) -> bool:
        return self._sem.acquire(timeout=timeout)

    def release(self):
        try:
            self._sem.release()
        except ValueError:
            pass
