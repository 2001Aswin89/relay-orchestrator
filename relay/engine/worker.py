"""Relay worker process. S00: logs a heartbeat line every 10 seconds."""

import logging
import os
import signal
import socket
import time

log = logging.getLogger("relay.worker")
HEARTBEAT_SECONDS = 10


def worker_id() -> str:
    return f"{socket.gethostname()}-{os.getpid()}"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    stop = False

    def _stop(*_: object) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    wid = worker_id()
    log.info("worker %s started", wid)
    while not stop:
        log.info("heartbeat worker=%s", wid)
        for _ in range(HEARTBEAT_SECONDS * 10):
            if stop:
                break
            time.sleep(0.1)
    log.info("worker %s stopped", wid)


if __name__ == "__main__":
    main()
