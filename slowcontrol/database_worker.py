"""Thread that stores the PLC readings in MySQL."""

import copy
import datetime
import logging
from dataclasses import dataclass

import mysql.connector

from slowcontrol import instruments as inst
from slowcontrol.database import SlowControlDatabase
from slowcontrol.plc import follow
from slowcontrol.shared import Worker

logger = logging.getLogger(__name__)

# A change is stored as two points, the old value just before the new one, so
# that plots show a step and not a slope.
STEP = datetime.timedelta(milliseconds=100)


@dataclass(frozen=True)
class Channel:
    """One table of readings to store."""

    path: tuple
    suffix: str = ""
    on_change: bool = False  # also store a reading as soon as it changes
    companion: tuple = ()  # table stored together with this one


def loop_modes(loop):
    return [Channel((loop, f"MODE{i}"), f"_MODE{i}", on_change=True) for i in range(4)]


# Channels by group. `instruments.DATABASE_RATE` sets how often each is stored.
CHANNELS = {
    "TT": [Channel(("TT", "FP", "value")), Channel(("TT", "BO", "value"))],
    "PT": [Channel(("PT", "value"))],
    "Valve": [Channel(("Valve", "OUT"), "_OUT", on_change=True)],
    "Switch": [Channel(("Switch", "OUT"), "_OUT", on_change=True)],
    "Din": [Channel(("Din", "value"), on_change=True)],
    "LOOPPID": [
        Channel(("LOOPPID", "EN"), "_EN", on_change=True),
        *loop_modes("LOOPPID"),
        Channel(("LOOPPID", "OUT"), "_OUT"),
        Channel(("LOOPPID", "IN"), "_IN"),
    ],
    "LOOP2PT": [Channel(("LOOP2PT", "OUT"), "_OUT", on_change=True), *loop_modes("LOOP2PT")],
    "REAL": [Channel(("LEFT_REAL", "value"))],
    "AD": [Channel(("AD", "value"))],
    "FLAG": [Channel(("FLAG", "INTLKD"), "_INTLKD", on_change=True, companion=("FLAG", "value"))],
    "FF": [Channel(("FF",), on_change=True)],
    "PARAM_B": [Channel(("PARA_B",), on_change=True)],
    "PARAM_F": [Channel(("PARA_F",))],
    "PARAM_I": [Channel(("PARA_I",))],
    "PARAM_T": [Channel(("PARA_T",))],
    "TIME": [Channel(("TIME",))],
}


class DatabaseWorker(Worker):
    def __init__(self, state):
        super().__init__(state)
        self.db = None
        self.data = copy.deepcopy(inst.DIC_PACK["data"])
        self.last_stored = copy.deepcopy(self.data)
        self.counters = dict.fromkeys(CHANNELS, 0)

    def cycle(self):
        timestamp = self.state.beat("database")
        with self.state.plc_lock:
            self.data = copy.deepcopy(self.state.plc_data["data"])
        self._ensure_connection()
        self.store(timestamp)

    def on_error(self, error):
        logger.error("Database cycle failed", exc_info=error)
        if isinstance(error, mysql.connector.Error):
            message = "Local database data saving error- Database is disconnected"
        else:
            message = "Local database update error"
        self.state.raise_alarm("Database Exception", message)

    def _ensure_connection(self):
        if self.db is not None and not self.db.is_connected():
            self.db.close()
            self.db = None
        if self.db is None:
            self.db = SlowControlDatabase()

    def store(self, timestamp):
        """Store the readings that changed or are due, then commit."""
        for group, channels in CHANNELS.items():
            for channel in channels:
                if channel.on_change:
                    self._store_changes(channel, timestamp)

            if self.counters[group] >= inst.DATABASE_RATE[group]:
                for channel in channels:
                    self._store_all(channel, timestamp)
                self.counters[group] = 0

        self.db.commit()
        for group in self.counters:
            self.counters[group] += 1

    def _store_changes(self, channel, timestamp):
        values = follow(self.data, channel.path)
        stored = follow(self.last_stored, channel.path)
        for name, value in values.items():
            if value != stored[name]:
                self.db.add(name + channel.suffix, timestamp - STEP, stored[name])
                self._store(channel, name, timestamp)

    def _store_all(self, channel, timestamp):
        for name in follow(self.data, channel.path):
            self._store(channel, name, timestamp)

    def _store(self, channel, name, timestamp):
        value = follow(self.data, channel.path)[name]
        self.db.add(name + channel.suffix, timestamp, value)
        if channel.companion:
            self.db.add(name, timestamp, follow(self.data, channel.companion)[name])
        follow(self.last_stored, channel.path)[name] = value
