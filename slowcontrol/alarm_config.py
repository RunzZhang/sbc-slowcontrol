"""Load and create the CSV file that stores the alarm limits.

Run `python -m slowcontrol.alarm_config` to create the file with default values.
"""

import csv

from slowcontrol import config
from slowcontrol import instruments as inst

FIELDS = ("Instrument", "Low_Limit", "High_Limit", "Active")

# Default (low, high, active) tables of each instrument group
DEFAULTS = (
    (inst.TT_FP_LOWLIMIT, inst.TT_FP_HIGHLIMIT, inst.TT_FP_ACTIVATED),
    (inst.TT_BO_LOWLIMIT, inst.TT_BO_HIGHLIMIT, inst.TT_BO_ACTIVATED),
    (inst.PT_LOWLIMIT, inst.PT_HIGHLIMIT, inst.PT_ACTIVATED),
    (inst.LEFT_REAL_LOWLIMIT, inst.LEFT_REAL_HIGHLIMIT, inst.LEFT_REAL_ACTIVATED),
    (inst.AD_LOWLIMIT, inst.AD_HIGHLIMIT, inst.AD_ACTIVATED),
    (inst.LOOPPID_ALARM_LO_LIM, inst.LOOPPID_ALARM_HI_LIM, inst.LOOPPID_ACTIVATED),
    (inst.DIN_LOWLIMIT, inst.DIN_HIGHLIMIT, inst.DIN_ACTIVATED),
)


def parse_value(text):
    """Convert a CSV cell back to a number or a boolean."""
    try:
        return float(text)
    except ValueError:
        return {"true": True, "false": False}.get(text.strip().lower(), text)


def load_limits(path=None):
    """Return the saved (low, high, active) limits, each as {instrument: value}."""
    with open(path or config.ALARM_CONFIG_PATH, newline="") as file:
        rows = list(csv.DictReader(file))
    return tuple(
        {row["Instrument"]: parse_value(row[field]) for row in rows} for field in FIELDS[1:]
    )


def write_defaults(path=None):
    """Create the configuration file with the default limits."""
    path = path or config.ALARM_CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(FIELDS)
        for low, high, active in DEFAULTS:
            writer.writerows((pid, low[pid], high[pid], active[pid]) for pid in low)


if __name__ == "__main__":
    write_defaults()
