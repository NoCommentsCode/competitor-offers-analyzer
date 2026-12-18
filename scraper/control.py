"""Кооперативная остановка и живой прогресс запусков (in-memory, один процесс сервера)."""
import threading

_LOCK = threading.Lock()
_RUNS: dict[str, dict] = {}


def start(key: str):
    with _LOCK:
        _RUNS[key] = {"stop": False, "stage": "starting", "done": 0, "total": 0, "detail": ""}


def request_stop(key: str) -> bool:
    with _LOCK:
        if key in _RUNS:
            _RUNS[key]["stop"] = True
            return True
    return False


def is_stopped(key) -> bool:
    if not key:
        return False
    with _LOCK:
        r = _RUNS.get(key)
        return bool(r and r["stop"])


def report(key, **kw):
    if not key:
        return
    with _LOCK:
        if key in _RUNS:
            _RUNS[key].update(kw)


def get(key: str):
    with _LOCK:
        r = _RUNS.get(key)
        return dict(r) if r else None


def finish(key: str):
    with _LOCK:
        _RUNS.pop(key, None)