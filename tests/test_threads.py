import socket
import time

import pytest

from slowcontrol import config, messages
from slowcontrol.gui_server import GUIServer
from slowcontrol.shared import Worker


@pytest.fixture
def server(state, monkeypatch):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        monkeypatch.setattr(config, "GUI_SERVER_PORT", probe.getsockname()[1])
    monkeypatch.setattr(GUIServer, "period", 0.01)
    server = GUIServer(state)
    server.start()
    yield server
    server.stop()
    server.join(timeout=2)
    assert not server.is_alive()


def connect():
    return socket.create_connection((config.GUI_SERVER_HOST, config.GUI_SERVER_PORT), timeout=2)


def test_gui_exchange(server, state):
    with connect() as gui:
        messages.send(gui, {"PV1344": "command"})
        reply = messages.receive(gui)
    assert reply == state.plc_data
    assert state.commands == {"PV1344": "command"}


def test_server_survives_disconnections(server):
    for _ in range(3):
        with connect() as gui:
            messages.send(gui, {})
            assert "data" in messages.receive(gui)


def test_worker_keeps_running_after_many_errors(state):
    class Broken(Worker):
        period = 0
        errors = 0

        def cycle(self):
            raise RuntimeError

        def on_error(self, error):
            self.errors += 1

    worker = Broken(state)
    worker.start()
    deadline = time.time() + 5
    while worker.errors < 5000 and time.time() < deadline:
        time.sleep(0.01)
    worker.stop()
    worker.join(timeout=2)
    assert worker.errors >= 5000
    assert not worker.is_alive()
