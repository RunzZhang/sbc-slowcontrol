"""Thread that exchanges data and commands with the GUI."""

import logging
import socket

from slowcontrol import config, messages
from slowcontrol.shared import Worker

logger = logging.getLogger(__name__)

CLIENT_TIMEOUT = 10  # seconds


class GUIServer(Worker):
    """Serve one GUI at a time.

    Running the GUI in its own process means that a GUI crash cannot interrupt
    data taking.
    """

    def __init__(self, state):
        super().__init__(state)
        self.server = socket.create_server(
            (config.GUI_SERVER_HOST, config.GUI_SERVER_PORT), backlog=1
        )

    def cycle(self):
        connection, address = self.server.accept()
        logger.info("GUI connected from %s", address)
        with connection:
            connection.settimeout(CLIENT_TIMEOUT)
            while not self._stop_event.is_set():
                self.state.beat("socket")
                commands = messages.receive(connection)
                with self.state.command_lock:
                    self.state.commands.update(commands)
                # Send outside the lock, so a slow GUI cannot block the PLC thread
                with self.state.plc_lock:
                    reply = messages.encode(self.state.plc_data)
                connection.sendall(reply)
                self.wait(self.period)

    def on_error(self, error):
        if self._stop_event.is_set():
            return
        logger.warning("GUI connection ended: %s", error)
        self.state.raise_alarm(
            "Socket Server updating Exception", "Socket Server updating loop broke. Restarting..."
        )

    def stop(self):
        super().stop()
        # shutdown() wakes up accept(); close() alone does not on Linux
        try:
            self.server.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.server.close()
