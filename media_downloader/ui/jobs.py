"""Download queue: runs jobs on a thread pool and reports back to the UI thread through Qt signals."""

import dataclasses
import time

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from ..core.downloader import Cancelled, Job, friendly_error, run_job


class JobSignals(QObject):
    progress = Signal(int, object, int, int, object, object)  # id, fraction|None, done, total, speed, eta
    meta = Signal(int, str, object)  # id, title, thumbnail bytes|None
    status = Signal(int, str)
    finished = Signal(int, object)  # id, Result
    failed = Signal(int, str, object, str)  # id, message, action, technical details
    cancelled = Signal(int)


class _Worker(QRunnable):
    def __init__(self, job: Job, settings, sig: JobSignals):
        super().__init__()
        self.job, self.settings, self.sig = job, settings, sig
        self.last = 0.0

    def _progress(self, fraction, done, total, speed, eta):
        now = time.monotonic()
        if now - self.last >= 0.1 or fraction == 1.0:  # at most 10 UI updates a second per job
            self.last = now
            self.sig.progress.emit(self.job.id, fraction, int(done or 0), int(total or 0), speed, eta)

    def run(self):
        jid = self.job.id
        try:
            result = run_job(
                self.job, self.settings, self._progress,
                lambda title, thumb: self.sig.meta.emit(jid, title, thumb),
                lambda text: self.sig.status.emit(jid, text),
            )
            self.sig.finished.emit(jid, result)
        except Cancelled:
            self.sig.cancelled.emit(jid)
        except Exception as e:  # every failure reaches the UI; a worker never dies silently
            msg, action, full = friendly_error(e)
            self.sig.failed.emit(jid, msg, action, full)


class JobManager(QObject):
    added = Signal(object)  # Job

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(4)
        self.sig = JobSignals()
        self.jobs: dict[int, Job] = {}
        self.pending: list[Job] = []
        self.running: dict[int, Job] = {}
        self.paused = False
        self._next_id = 1
        for s in (self.sig.finished, self.sig.failed, self.sig.cancelled):
            s.connect(self._done)

    def add(self, kind: str, url: str, mode: str | None = None):
        """Queue a link. Returns the Job, or None if the same link is already queued or running."""
        if any(j.url == url for j in [*self.pending, *self.running.values()]):
            return None
        if mode is None:
            mode = {"instagram": "mp4", "spotify": "mp3"}.get(kind, self.settings.youtube_mode)
        job = Job(kind=kind, url=url, mode=mode, id=self._next_id)
        self._next_id += 1
        self.jobs[job.id] = job
        self.pending.append(job)
        self.added.emit(job)
        self._pump()
        return job

    def retry(self, job_id: int) -> None:
        job = self.jobs.get(job_id)
        if job and job_id not in self.running and job not in self.pending:
            job.cancel_requested = False
            self.pending.append(job)
            self._pump()

    def cancel(self, job_id: int) -> None:
        job = self.jobs.get(job_id)
        if job in self.pending:
            self.pending.remove(job)
            self.sig.cancelled.emit(job_id)
        elif job_id in self.running:
            job.cancel_requested = True  # the worker stops at its next progress tick

    def forget(self, job_id: int) -> None:
        if job_id not in self.running and self.jobs.get(job_id) not in self.pending:
            self.jobs.pop(job_id, None)

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        self._pump()

    def active_count(self) -> int:
        return len(self.pending) + len(self.running)

    def _pump(self) -> None:
        while not self.paused and self.pending and len(self.running) < self.settings.parallel:
            job = self.pending.pop(0)
            self.running[job.id] = job
            # Workers get a snapshot so a settings change mid-download can't half-apply.
            self.pool.start(_Worker(job, dataclasses.replace(self.settings), self.sig))

    def _done(self, job_id: int, *_):
        self.running.pop(job_id, None)
        self._pump()
