"""Relay worker process: heartbeat, claim a run, process it, release."""

import logging
import os
import signal
import socket
import time

from relay import db
from relay.config import get_settings
from relay.engine import claim
from relay.engine.executor import Executor

log = logging.getLogger("relay.worker")


def worker_id() -> str:
    return f"{socket.gethostname()}-{os.getpid()}"


class Worker:
    def __init__(self, wid: str | None = None, session_factory=None, executor=None):
        self.id = wid or worker_id()
        self.settings = get_settings()
        self.session_factory = session_factory or db.get_sessionmaker()
        self.executor = executor or Executor(self.session_factory, self.id)
        self.stopping = False

    def startup(self) -> None:
        with self.session_factory() as session:
            cleared = claim.clear_stale_leases(session)
        log.info("worker %s started; cleared %d stale lease(s)", self.id, cleared)

    def tick(self) -> str | None:
        """One loop pass. Returns the run id it handled, if any."""
        with self.session_factory() as session:
            claim.heartbeat(session, self.id)
            run_id = claim.claim(session, self.id, self.settings.lease_seconds)
            if run_id is None:
                return None
        log.info("claimed %s", run_id)
        try:
            self.executor.process(run_id)
        finally:
            with self.session_factory() as session:
                claim.release(session, run_id, self.id)  # no-op if already released
        return run_id

    def run_forever(self) -> None:
        self.startup()
        while not self.stopping:
            try:
                self.tick()
            except Exception:
                log.exception("worker loop error")
            time.sleep(self.settings.worker_poll_seconds)
        log.info("worker %s stopped", self.id)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    worker = Worker()

    def _stop(*_: object) -> None:
        worker.stopping = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    worker.run_forever()


if __name__ == "__main__":
    main()
