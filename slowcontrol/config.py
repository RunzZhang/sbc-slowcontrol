"""Deployment settings, read from environment variables.

No password or token belongs in this repository. See `.env.example` for the
full list of variables.
"""

import os
from pathlib import Path

# Modbus devices on the experiment network
MODBUS_PORT = int(os.environ.get("SBC_MODBUS_PORT", "502"))
NI_HOST = os.environ.get("SBC_NI_HOST", "")
BECKHOFF_HOST = os.environ.get("SBC_BECKHOFF_HOST", "")
ARDUINO_HOST = os.environ.get("SBC_ARDUINO_HOST", "")

# Private JSON file with the real Modbus addresses. Without it, the fake addresses
# in `instruments.py` are used.
ADDRESS_FILE = os.environ.get("SBC_ADDRESS_FILE", "")

# Local socket between the daemon and the GUI. Messages are pickled, so this
# must stay on the loopback interface.
GUI_SERVER_HOST = "127.0.0.1"
GUI_SERVER_PORT = int(os.environ.get("SBC_GUI_PORT", "6666"))

# Slow control MySQL database
DB_HOST = os.environ.get("SBC_DB_HOST", "localhost")
DB_USER = os.environ.get("SBC_DB_USER", "slowcontrol")
DB_NAME = os.environ.get("SBC_DB_NAME", "SBCslowcontrol")
DB_PASSWORD = os.environ.get("SLOWCONTROL_LOCAL_TOKEN")

# Remote alarm database, reached through an SSH tunnel
WATCHDOG_SSH_HOST = os.environ.get("SBC_WATCHDOG_SSH_HOST", "")
WATCHDOG_SSH_USER = os.environ.get("SBC_WATCHDOG_SSH_USER", "")
WATCHDOG_SSH_PASSWORD = os.environ.get("PEGASUS_SSH_TOKEN")
WATCHDOG_DB_USER = os.environ.get("SBC_WATCHDOG_DB_USER", "")
WATCHDOG_DB_NAME = os.environ.get("SBC_WATCHDOG_DB_NAME", "")
WATCHDOG_DB_PASSWORD = os.environ.get("COUPP_SQL_TOKEN")

# Slack alarm channel
SLACK_TOKEN = os.environ.get("SLACK_BOT_TOKEN")
SLACK_CHANNEL_ID = os.environ.get("SLACK_CHANNEL_ID", "")

# Settings without a usable default, checked when the daemon starts
REQUIRED = {
    "SBC_ADDRESS_FILE": ADDRESS_FILE,
    "SBC_NI_HOST": NI_HOST,
    "SBC_BECKHOFF_HOST": BECKHOFF_HOST,
    "SBC_ARDUINO_HOST": ARDUINO_HOST,
    "SLOWCONTROL_LOCAL_TOKEN": DB_PASSWORD,
    "SBC_WATCHDOG_SSH_HOST": WATCHDOG_SSH_HOST,
    "SBC_WATCHDOG_SSH_USER": WATCHDOG_SSH_USER,
    "PEGASUS_SSH_TOKEN": WATCHDOG_SSH_PASSWORD,
    "SBC_WATCHDOG_DB_USER": WATCHDOG_DB_USER,
    "SBC_WATCHDOG_DB_NAME": WATCHDOG_DB_NAME,
    "COUPP_SQL_TOKEN": WATCHDOG_DB_PASSWORD,
    "SLACK_BOT_TOKEN": SLACK_TOKEN,
    "SLACK_CHANNEL_ID": SLACK_CHANNEL_ID,
}


def missing_settings():
    """Return the settings that are empty or still have their example value."""
    return [name for name, value in REQUIRED.items() if not value or "change-me" in value]


# Alarm limits loaded when the daemon starts
ALARM_CONFIG_PATH = Path(
    os.environ.get("SBC_ALARM_CONFIG", "~/.config/sbcconfig/sbc_alarm_config.csv")
).expanduser()
