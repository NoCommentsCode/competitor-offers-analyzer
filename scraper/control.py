"""
Кооперативная остановка и живой прогресс запусков (in-memory).

Сбор идёт в отдельном потоке, а HTTP-запросы — в основном цикле; общий словарь
под threading.Lock позволяет безопасно передавать флаг остановки и метрики
прогресса между ними. Данные живут в памяти одного процесса — поэтому сервер
должен работать в один worker.
"""

import threading

_LOCK = threading.Lock()
_RUNS: dict[str, dict] = {}


def start(key: str):
    """
    Регистрирует запуск: сбрасывает флаг остановки и начальное состояние прогресса.
    """
    with _LOCK:
        _RUNS[key] = {"stop": False, "stage": "starting", "done": 0, "total": 0, "detail": ""}


def request_stop(key: str) -> bool:
    """
    Просит остановить запуск; True, если такой ключ активен.

    Сборщик проверяет флаг между шагами и завершается сам, сохраняя собранное.
    """
    with _LOCK:
        if key in _RUNS:
            _RUNS[key]["stop"] = True
            return True
    return False


def is_stopped(key) -> bool:
    """
    Проверяет флаг остановки; для None-ключа всегда False (CLI без контроля).
    """
    if not key:
        return False
    with _LOCK:
        r = _RUNS.get(key)
        return bool(r and r["stop"])


def report(key, **kw):
    """
    Обновляет прогресс запуска (stage, done, total, detail) из любого потока.
    """
    if not key:
        return
    with _LOCK:
        if key in _RUNS:
            _RUNS[key].update(kw)


def get(key: str):
    """
    Возвращает копию состояния прогресса или None, если запуск не зарегистрирован.
    """
    with _LOCK:
        r = _RUNS.get(key)
        return dict(r) if r else None


def finish(key: str):
    """
    Удаляет состояние запуска после завершения (успех, остановка или падение).
    """
    with _LOCK:
        _RUNS.pop(key, None)