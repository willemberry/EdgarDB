"""Bound concurrent SQLite work without dropping queued requests silently."""
from collections import deque
from contextlib import contextmanager
from threading import Event, Lock


class ReadAdmission:
    """FIFO permit handoff; timed-out clients are removed under the same lock.

    Scope is a server process, not a cluster-wide rate limit. Latency includes
    queueing; callers may return a retryable error when the queue is full.
    """
    def __init__(self, slots=2, max_waiters=250):
        if not 1 <= slots <= 64 or not 0 <= max_waiters <= 1000:
            raise ValueError("Invalid read admission limits")
        self.available = slots
        self.max_waiters = max_waiters
        self.lock = Lock()
        self.waiters = deque()

    def acquire(self, timeout=None):
        with self.lock:
            if self.available:
                self.available -= 1
                return True
            if len(self.waiters) >= self.max_waiters:
                return False
            waiter = Event()
            self.waiters.append(waiter)
        if waiter.wait(timeout):
            return True
        with self.lock:
            # A concurrent release may have handed us a permit just after
            # the wait expired. Consume it rather than losing capacity.
            if waiter.is_set():
                return True
            self.waiters.remove(waiter)
            return False

    def release(self):
        with self.lock:
            if self.waiters:
                self.waiters.popleft().set()
            else:
                self.available += 1

    @contextmanager
    def slot(self, timeout=None):
        granted = self.acquire(timeout)
        try:
            yield granted
        finally:
            if granted:
                self.release()
