"""Threads that report alarms to Slack and to the remote alarm database."""

import logging

from slack_sdk import WebClient

from slowcontrol import config
from slowcontrol import instruments as inst
from slowcontrol.database import AlarmDatabase
from slowcontrol.shared import Worker, join_messages

logger = logging.getLogger(__name__)

RETRY_DELAY = 60  # seconds to wait after a failed connection


class SlackWorker(Worker):
    """Post the active alarms to Slack every `MAINALARM_RATE` cycles."""

    def __init__(self, state):
        super().__init__(state)
        self.counter = 0
        # Everything seen since the last message, so that an alarm that has
        # already cleared is still reported
        self.unsent = {}

    def cycle(self):
        self.state.beat("slack")
        with self.state.alarm_lock:
            self.unsent.update(self.state.alarms)

        if self.counter >= inst.MAINALARM_RATE:
            if self.unsent:
                self._post(join_messages(self.unsent))
            with self.state.alarm_lock:
                self.state.alarms.clear()
            self.unsent.clear()
            self.counter = 0
        self.counter += 1

    @staticmethod
    def _post(message):
        client = WebClient(token=config.SLACK_TOKEN)
        client.chat_postMessage(channel=config.SLACK_CHANNEL_ID, text=message)

    def on_error(self, error):
        logger.error("Slack message failed", exc_info=error)
        self.state.raise_alarm("Slack Exception", "Slack Connection Error")
        self.unsent.clear()
        self.wait(RETRY_DELAY)


class WatchdogWorker(Worker):
    """Check that the other threads are alive and forward alarms off site.

    This path does not depend on Slack, so alarms still get out if Slack or the
    Slack thread is down.
    """

    # Thread name: (allowed seconds without a heartbeat, alarm name, message)
    TIMEOUTS = {
        "plc": (inst.PLC_HOLD, "PLC CONNECTION TIMEOUT", "PLC"),
        "slack": (inst.SLACK_HOLD, "SLACK TIMEOUT", "Slack"),
        "database": (inst.DATABASE_HOLD, "DATABASE TIMEOUT", "Database"),
    }

    def __init__(self, state):
        super().__init__(state)
        self.alarm_db = AlarmDatabase()
        self.counter = 0
        self.clear_counter = 0
        self.failures = 0
        self.unsent = {}

    def cycle(self):
        self._check_heartbeats(self.state.beat("watchdog"))
        with self.state.alarm_lock:
            self.unsent.update(self.state.alarms)

        if self.counter >= inst.MAINALARM_RATE:
            if self.unsent:
                self.alarm_db.report_alarm(join_messages(self.unsent))
            else:
                self.alarm_db.report_ok()
            self.counter = 0
            # Alarms are normally cleared by the Slack thread. This clears them
            # if that thread is not running.
            if self.clear_counter >= inst.MAINALARM_LONG_RATE:
                with self.state.alarm_lock:
                    self.unsent.clear()
                    self.state.alarms.clear()
                self.clear_counter = 0

        self.counter += 1
        self.clear_counter += 1
        self.failures = 0

    def _check_heartbeats(self, timestamp):
        with self.state.time_lock:
            heartbeats = dict(self.state.heartbeats)
        for name, (timeout, alarm, label) in self.TIMEOUTS.items():
            if (timestamp - heartbeats[name]).total_seconds() > timeout:
                self.state.raise_alarm(alarm, f"{label} has not updated for {timeout} s")

    def on_error(self, error):
        logger.error("Watchdog update failed", exc_info=error)
        # Only the first few failures of each hour raise an alarm
        if self.failures <= inst.COUPP_trigger_MID:
            self.state.raise_alarm(
                "COUPP_server_connection_error",
                "Failed to connect to the remote alarm database. Restarting",
            )
        elif self.failures >= inst.COUPP_trigger_RATE:
            self.failures = 0
        self.failures += 1
        self.unsent.clear()
        self.wait(RETRY_DELAY)
