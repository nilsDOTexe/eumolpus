"""Background jobs (narrate, render) with progress, persisted in SQLite.

One worker thread runs jobs one after another: Kokoro and Chromium already use all CPU cores, so
running two heavy jobs at once would only make both slower. Every change is published on the
event bus, which Studio follows over Server-Sent Events.
"""

from __future__ import annotations

import json
import queue
import sqlite3
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Callable, Optional


class EventBus:
    def __init__(self):
        self._subs: list[Callable[[dict], None]] = []
        self._lock = threading.Lock()

    def subscribe(self, fn: Callable[[dict], None]) -> Callable[[], None]:
        with self._lock:
            self._subs.append(fn)

        def unsubscribe() -> None:
            with self._lock:
                if fn in self._subs:
                    self._subs.remove(fn)
        return unsubscribe

    def publish(self, event: dict) -> None:
        with self._lock:
            subs = list(self._subs)
        for fn in subs:
            try:
                fn(event)
            except Exception:  # a broken subscriber must not stop the others
                pass


class Job:
    def __init__(self, row: dict):
        self.__dict__.update(row)

    def to_json(self) -> dict:
        d = dict(self.__dict__)
        d["result"] = json.loads(d["result"]) if d.get("result") else None
        return d


Runner = Callable[["JobContext"], Optional[dict]]


class JobContext:
    def __init__(self, manager: "JobManager", job_id: str, lesson: str, params: dict):
        self.manager = manager
        self.id = job_id
        self.lesson = lesson
        self.params = params
        self.cancel = threading.Event()
        self._last = 0.0

    def progress(self, fraction: float, message: str = "") -> None:
        now = time.time()
        if now - self._last < 0.25 and fraction < 1.0:
            return
        self._last = now
        self.manager._update(self.id, progress=round(max(0.0, min(1.0, fraction)), 4), message=message)


class JobManager:
    def __init__(self, db: Path, bus: EventBus):
        self.db_path = Path(db)
        self.bus = bus
        self.runners: dict[str, Runner] = {}
        self._q: "queue.Queue[str]" = queue.Queue()
        self._lock = threading.Lock()
        self._contexts: dict[str, JobContext] = {}
        self._db = sqlite3.connect(self.db_path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("""create table if not exists jobs (
                id text primary key, lesson text, kind text, status text, progress real, message text,
                params text, result text, error text, created real, started real, finished real)""")
            self._db.execute("update jobs set status='failed', error='Interrupted by a restart', finished=? "
                             "where status in ('queued','running')", (time.time(),))
            self._db.commit()
        self._thread = threading.Thread(target=self._work, name="slidesync-jobs", daemon=True)
        self._thread.start()

    def register(self, kind: str, runner: Runner) -> None:
        self.runners[kind] = runner

    def _row(self, job_id: str) -> Optional[Job]:
        with self._lock:
            r = self._db.execute("select * from jobs where id=?", (job_id,)).fetchone()
        return Job(dict(r)) if r else None

    def get(self, job_id: str) -> Optional[Job]:
        return self._row(job_id)

    def list(self, lesson: Optional[str] = None, limit: int = 50) -> list[Job]:
        with self._lock:
            if lesson:
                rows = self._db.execute("select * from jobs where lesson=? order by created desc limit ?",
                                        (lesson, limit)).fetchall()
            else:
                rows = self._db.execute("select * from jobs order by created desc limit ?", (limit,)).fetchall()
        return [Job(dict(r)) for r in rows]

    def active(self, lesson: str, kind: str) -> Optional[Job]:
        with self._lock:
            r = self._db.execute("select * from jobs where lesson=? and kind=? and status in ('queued','running') "
                                 "order by created desc limit 1", (lesson, kind)).fetchone()
        return Job(dict(r)) if r else None

    def submit(self, kind: str, lesson: str, params: Optional[dict] = None) -> Job:
        if kind not in self.runners:
            raise ValueError(f"unknown job kind {kind}")
        job_id = uuid.uuid4().hex[:12]
        with self._lock:
            self._db.execute("insert into jobs values (?,?,?,?,?,?,?,?,?,?,?,?)",
                             (job_id, lesson, kind, "queued", 0.0, "Waiting", json.dumps(params or {}), None, None,
                              time.time(), None, None))
            self._db.commit()
        self._q.put(job_id)
        job = self._row(job_id)
        self.bus.publish({"type": "job", "job": job.to_json()})
        return job

    def cancel(self, job_id: str) -> bool:
        job = self._row(job_id)
        if not job or job.status not in ("queued", "running"):
            return False
        ctx = self._contexts.get(job_id)
        if ctx:
            ctx.cancel.set()
        if job.status == "queued":
            self._update(job_id, status="cancelled", message="Cancelled", finished=time.time())
        return True

    def delete_for_lesson(self, lesson: str) -> None:
        for job in self.list(lesson, 1000):
            self.cancel(job.id)
        with self._lock:
            self._db.execute("delete from jobs where lesson=? and status not in ('queued','running')", (lesson,))
            self._db.commit()

    def _update(self, job_id: str, **fields) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._lock:
            self._db.execute(f"update jobs set {cols} where id=?", (*fields.values(), job_id))
            self._db.commit()
        job = self._row(job_id)
        if job:
            self.bus.publish({"type": "job", "job": job.to_json()})

    def _work(self) -> None:
        while True:
            job_id = self._q.get()
            job = self._row(job_id)
            if job is None or job.status != "queued":
                continue
            ctx = JobContext(self, job_id, job.lesson, json.loads(job.params or "{}"))
            self._contexts[job_id] = ctx
            self._update(job_id, status="running", started=time.time(), message="Starting")
            try:
                result = self.runners[job.kind](ctx)
                if ctx.cancel.is_set():
                    raise Cancel()
                self._update(job_id, status="done", progress=1.0, message="Done", finished=time.time(),
                             result=json.dumps(result or {}))
            except Exception as e:  # noqa: BLE001 - every failure is reported on the job
                cancelled = ctx.cancel.is_set() or isinstance(e, Cancel) or type(e).__name__ == "Cancelled"
                self._update(job_id, status="cancelled" if cancelled else "failed", finished=time.time(),
                             message="Cancelled" if cancelled else "Failed",
                             error=None if cancelled else (str(e) or type(e).__name__))
                if not cancelled:
                    traceback.print_exc()
            finally:
                self._contexts.pop(job_id, None)


class Cancel(Exception):
    pass
