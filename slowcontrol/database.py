"""Access to the slow control database and the remote alarm database."""

import time
from contextlib import contextmanager

import mysql.connector
import pymysql
from sshtunnel import SSHTunnelForwarder

from slowcontrol import config

MYSQL_PORT = 3306
SSH_PORT = 22


class SlowControlDatabase:
    """Local MySQL database that stores the instrument history."""

    INSERT = "INSERT INTO DataStorage (Instrument, Time, Value) VALUES(%s, %s, %s);"

    def __init__(self):
        self.connection = mysql.connector.connect(
            host=config.DB_HOST,
            user=config.DB_USER,
            passwd=config.DB_PASSWORD,
            database=config.DB_NAME,
        )
        self.cursor = self.connection.cursor()
        self.pending = []

    def is_connected(self):
        return self.connection.is_connected()

    def add(self, instrument, timestamp, value):
        """Queue one reading. Nothing is written until `commit()`."""
        self.pending.append((instrument, timestamp, value))

    def commit(self):
        """Write the queued readings in time order."""
        if not self.pending:
            return
        for row in sorted(self.pending, key=lambda row: row[1]):
            self.cursor.execute(self.INSERT, row)
        self.connection.commit()
        self.pending.clear()

    def close(self):
        self.connection.close()


class AlarmDatabase:
    """Remote database watched by the collaboration's alarm system.

    The remote side raises its own alarm if this row stops being updated, which
    covers the case where the slow control machine itself is down.
    """

    UPDATE = "UPDATE sbc_FNAL_alarms " "SET datime=%s, alarm_state=%s, alarm_message=%s WHERE id=1;"

    @contextmanager
    def _connect(self):
        with SSHTunnelForwarder(
            (config.WATCHDOG_SSH_HOST, SSH_PORT),
            ssh_username=config.WATCHDOG_SSH_USER,
            ssh_password=config.WATCHDOG_SSH_PASSWORD,
            remote_bind_address=("localhost", MYSQL_PORT),
        ) as tunnel:
            connection = pymysql.connect(
                host="localhost",
                user=config.WATCHDOG_DB_USER,
                passwd=config.WATCHDOG_DB_PASSWORD,
                database=config.WATCHDOG_DB_NAME,
                port=tunnel.local_bind_port,
            )
            try:
                yield connection
            finally:
                connection.close()

    def _update(self, alarm_state, message):
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(self.UPDATE, (int(time.time()), alarm_state, message))
            connection.commit()

    def report_ok(self):
        self._update("OK", "AOK")

    def report_alarm(self, message):
        self._update("ALARM", message)
