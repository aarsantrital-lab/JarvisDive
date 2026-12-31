"""One thread that owns COM objects (speech, volume), so they are never used from a thread that didn't create them."""
import logging
import queue
import threading

log = logging.getLogger("com")
_jobs = queue.Queue()


def _run():
    import comtypes
    comtypes.CoInitialize()
    while True:
        job = _jobs.get()
        try:
            job()
        except Exception:
            log.warning("job failed", exc_info=True)


threading.Thread(target=_run, daemon=True, name="com").start()


def post(job):
    _jobs.put(job)
