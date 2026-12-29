"""Entry point of the background daemon.

Usage: python -m slowcontrol.daemon
"""

import logging
import signal
import time

from slowcontrol import config
from slowcontrol.alarm_workers import SlackWorker, WatchdogWorker
from slowcontrol.database_worker import DatabaseWorker
from slowcontrol.gui_server import GUIServer
from slowcontrol.plc_worker import PLCWorker
from slowcontrol.shared import SharedState

logger = logging.getLogger(__name__)

# The PLC comes first so that the other threads start with real readings
WORKERS = (PLCWorker, DatabaseWorker, WatchdogWorker, GUIServer, SlackWorker)
START_DELAY = 0.5  # seconds


def main():
    missing = config.missing_settings()
    if missing:
        raise SystemExit(f"Missing environment variables: {', '.join(missing)}")

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(threadName)s: %(message)s"
    )
    state = SharedState()
    workers = [worker(state) for worker in WORKERS]

    def stop(*_):
        logger.info("Stopping")
        for worker in workers:
            worker.stop()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    for worker in workers:
        worker.start()
        time.sleep(START_DELAY)
    for worker in workers:
        worker.join()


if __name__ == "__main__":
    main()
