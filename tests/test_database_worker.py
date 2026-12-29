import datetime

import pytest

from slowcontrol import instruments as inst
from slowcontrol.database_worker import STEP, DatabaseWorker

NOW = datetime.datetime(2026, 1, 1)


class FakeDatabase:
    def __init__(self):
        self.rows = []

    def add(self, *row):
        self.rows.append(row)

    def commit(self):
        pass


@pytest.fixture
def worker(state):
    worker = DatabaseWorker(state)
    worker.db = FakeDatabase()
    return worker


def rows_for(worker, name):
    return [row for row in worker.db.rows if row[0] == name]


def test_change_is_stored_as_a_step(worker):
    worker.data["Valve"]["OUT"]["PV1344"] = True
    worker.store(NOW)
    assert rows_for(worker, "PV1344_OUT") == [
        ("PV1344_OUT", NOW - STEP, 0),
        ("PV1344_OUT", NOW, True),
    ]


def test_unchanged_value_is_not_repeated(worker):
    worker.data["Valve"]["OUT"]["PV1344"] = True
    worker.store(NOW)
    worker.store(NOW)
    assert len(rows_for(worker, "PV1344_OUT")) == 2


def test_periodic_storage(worker):
    cycles = 2 * inst.DATABASE_RATE["PT"] + 1
    for _ in range(cycles):
        worker.store(NOW)
    assert len(rows_for(worker, "PT1325")) == 2


def test_pump_mode_change_is_stored(worker):
    mode = worker.data["LOOP2PT"]["MODE1"]
    mode["PUMP3305"] = not mode["PUMP3305"]
    worker.store(NOW)
    assert len(rows_for(worker, "PUMP3305_MODE1")) == 2
