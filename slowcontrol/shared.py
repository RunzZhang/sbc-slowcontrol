"""State shared between the daemon threads, and small time helpers."""

import copy
import datetime
import threading

from slowcontrol import instruments


def now():
    """Current time, truncated to 0.1 s."""
    current = datetime.datetime.now()
    return current.replace(microsecond=current.microsecond // 100_000 * 100_000)


def join_messages(messages):
    """Combine a {source: text} dictionary into one multi-line message."""
    return "".join("\n" + text for text in messages.values())


class SharedState:
    """Data exchanged between threads, with one lock for each kind of data."""

    def __init__(self):
        self.plc_data = copy.deepcopy(instruments.DIC_PACK)
        self.plc_lock = threading.Lock()

        # Commands from the GUI, waiting to be sent to the PLC
        self.commands = {}
        self.command_lock = threading.Lock()

        # Active alarm messages, by instrument or subsystem
        self.alarms = {}
        self.alarm_lock = threading.Lock()

        # Last time each thread completed a cycle, used by the watchdog
        start = now()
        self.heartbeats = {
            name: start for name in ("plc", "database", "slack", "socket", "watchdog")
        }
        self.time_lock = threading.Lock()

    def beat(self, name):
        """Record that a thread is alive and return the timestamp."""
        timestamp = now()
        with self.time_lock:
            self.heartbeats[name] = timestamp
        return timestamp

    def raise_alarm(self, source, message):
        with self.alarm_lock:
            self.alarms[source] = message

    def clear_alarm(self, source):
        with self.alarm_lock:
            self.alarms.pop(source, None)


class Worker(threading.Thread):
    """Thread that repeats `cycle()` until `stop()` is called.

    A cycle handles its own expected errors. Anything unexpected is passed to
    `on_error()`, and the loop then continues, so one failure never ends the
    thread.
    """

    period = 1  # seconds between cycles

    def __init__(self, state):
        super().__init__(name=type(self).__name__)
        self.state = state
        self._stop_event = threading.Event()

    def cycle(self):
        raise NotImplementedError

    def on_error(self, error):
        raise NotImplementedError

    def wait(self, seconds):
        """Sleep, but return early if the thread is asked to stop."""
        self._stop_event.wait(seconds)

    def run(self):
        while not self._stop_event.is_set():
            try:
                self.cycle()
            except Exception as error:
                self.on_error(error)
            self.wait(self.period)

    def stop(self):
        self._stop_event.set()
