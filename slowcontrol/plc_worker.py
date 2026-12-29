"""Thread that polls the PLC, sends commands and checks alarm limits."""

import logging

from slowcontrol import instruments as inst
from slowcontrol.plc import LIMIT_PATHS, PLC, follow, limit_tables
from slowcontrol.shared import Worker

logger = logging.getLogger(__name__)

# Cycles between repeated messages for the same alarm, by instrument
REPEAT_RATES = {
    "TT_FP": inst.TT_FP_RATE,
    "TT_BO": inst.TT_BO_RATE,
    "PT": inst.PT_RATE,
    "LEFT_REAL": inst.LEFT_REAL_RATE,
    "AD": inst.AD_RATE,
    "Din": inst.DIN_RATE,
    "LOOPPID": inst.LOOPPID_RATE,
}


class PLCWorker(Worker):
    def __init__(self, state):
        super().__init__(state)
        self.plc = PLC(state)
        self.alarm_counters = {
            group: dict.fromkeys(rates, 0) for group, rates in REPEAT_RATES.items()
        }

    def run(self):
        try:
            super().run()
        finally:
            self.plc.close()

    def cycle(self):
        self.state.beat("plc")
        self.plc.read_all()
        with self.state.command_lock:
            self.plc.execute(self.state.commands)
        self.check_alarms()

    def on_error(self, error):
        logger.error("PLC cycle failed", exc_info=error)
        self.state.raise_alarm("PLC updating Exception", "PLC alarm check. Restarting...")
        # Drop the commands, otherwise a bad one would fail again every cycle
        with self.state.command_lock:
            self.state.commands.clear()

    def check_alarms(self):
        for group in LIMIT_PATHS:
            self._check_group(group)
        self.plc.packet["MainAlarm"] = any(
            any(follow(self.plc.packet["Alarm"], path).values()) for path in LIMIT_PATHS.values()
        )

    def _check_group(self, group):
        path = LIMIT_PATHS[group]
        data = follow(self.plc.packet["data"], path)
        values = data["OUT"] if group == "LOOPPID" else data["value"]
        alarms = follow(self.plc.packet["Alarm"], path)
        low, high, active = limit_tables(self.plc.packet, group)

        for name, value in values.items():
            if not active[name]:
                alarms[name] = False
                self.state.clear_alarm(name)
            elif float(low[name]) >= float(high[name]):
                logger.warning("%s: low limit should be below high limit", name)
            elif float(value) <= float(low[name]) or float(value) >= float(high[name]):
                alarms[name] = True
                self._report(group, name, value, low[name], high[name])
            else:
                alarms[name] = False
                self.state.clear_alarm(name)

    def _report(self, group, name, value, low, high):
        """Queue an alarm message, at most once every `rate` cycles."""
        counters = self.alarm_counters[group]
        if counters[name] >= REPEAT_RATES[group][name]:
            self.state.raise_alarm(
                name,
                f"SBC alarm: {name} is out of range: CURRENT VALUE: {value}, "
                f"LO_LIM: {low}, HI_LIM: {high}",
            )
            counters[name] = 0
        counters[name] += 1
