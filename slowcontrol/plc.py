"""Read and control the instruments over Modbus.

Three devices are polled:

* NI FieldPoint: RTD temperatures ("FP")
* Beckhoff PLC: temperatures, pressures, valves, heaters, interlocks, procedures ("BO")
* Arduino: liquid level sensors ("AD")
"""

import copy
import logging
import struct
import time

from pymodbus.client.sync import ModbusTcpClient

from slowcontrol import config
from slowcontrol import instruments as inst
from slowcontrol.alarm_config import load_limits

logger = logging.getLogger(__name__)

UNIT = 0x01
KELVIN_OFFSET = 273.15
FP_MAX_VALID = 849  # readings at or above this are fault codes, not temperatures


def bit(position):
    return 1 << position


# Status bits, as {field: mask}. A field is True if any bit of its mask is set.
VALVE_BITS = {
    "OUT": bit(0),
    "Busy": bit(1) | bit(2),
    "INTLKD": bit(3),
    "MAN": bit(4),
    "ERR": bit(5),
}
SWITCH_BITS = {"OUT": bit(0), "INTLKD": bit(3), "MAN": bit(4), "ERR": bit(5)}
LOOPPID_BITS = {
    "MODE0": bit(0),
    "MODE1": bit(1),
    "MODE2": bit(2),
    "MODE3": bit(3),
    "INTLKD": bit(8),
    "MAN": bit(9),
    "ERR": bit(10),
    "SATHI": bit(11),
    "SATLO": bit(12),
    "Busy": bit(13) | bit(14),
    "EN": bit(15),
}
LOOP2PT_BITS = {
    "OUT": bit(0),
    "Busy": bit(1) | bit(2),
    "INTLKD": bit(3),
    "MAN": bit(4),
    "ERR": bit(5),
    "MODE0": bit(6),
    "MODE1": bit(7),
    "MODE2": bit(8),
    "MODE3": bit(9),
}
PROCEDURE_BITS = {"Running": bit(0), "INTLKD": bit(1)}
# TODO: "Busy" overlaps with "COND" on bit 2. Confirm against the PLC program.
INTERLOCK_BITS = {"value": bit(0), "EN": bit(1), "COND": bit(2), "Busy": bit(2) | bit(3)}
FLAG_BITS = {"value": bit(0), "Busy": bit(1) | bit(2), "INTLKD": bit(3)}

# Float parameters, as {field: offset from the base address}
LOOPPID_FLOATS = {
    "OUT": 2,
    "IN": 4,
    "HI_LIM": 6,
    "LO_LIM": 8,
    "SET0": 10,
    "SET1": 12,
    "SET2": 14,
    "SET3": 16,
}
LOOP2PT_FLOATS = {"SET1": 2, "SET2": 4, "SET3": 6}

# Command bits
OPEN_BIT = bit(1)
CLOSE_BIT = bit(2)
ON_OFF_COMMANDS = {
    "valve": {"OPEN": OPEN_BIT, "CLOSE": CLOSE_BIT},
    "switch": {"ON": OPEN_BIT, "OFF": CLOSE_BIT},
    "LOOP2PT_power": {"OPEN": OPEN_BIT, "CLOSE": CLOSE_BIT},
    "FLAG": {"OPEN": OPEN_BIT, "CLOSE": CLOSE_BIT},
    "heater_power": {"EN": bit(13), "DISEN": bit(14)},
    "heater_setmode": {"SET0": bit(4), "SET1": bit(5), "SET2": bit(6), "SET3": bit(7)},
    "LOOP2PT_setmode": {"SET0": bit(10), "SET1": bit(11), "SET2": bit(12), "SET3": bit(13)},
}
INTERLOCK_COMMANDS = {"ON": bit(3), "OFF": bit(4), "RESET": bit(5)}
PROCEDURE_COMMANDS = {"Start": bit(2), "Stop": bit(3), "Abort": bit(4)}
TRIGGER_BIT = bit(15)

# Pressure cycle triggers, as {command field: PLC flag}
PRESSURE_CYCLE_TRIGGERS = {
    "ABORT_FF": "PCYCLE_ABORT_FF",
    "FASTCOMP_FF": "PCYCLE_FASTCOMP_FF",
    "SLOWCOMP_FF": "PCYCLE_SLOWCOMP_FF",
    "CYLEQ_FF": "PCYCLE_CYLEQ_FF",
    "ACCHARGE_FF": "PCYCLE_ACCHARGE_FF",
    "CYLBLEED_FF": "PCYCLE_CYLBLEED_FF",
}

# Where each group of alarm limits is stored in the data dictionary
LIMIT_PATHS = {
    "TT_FP": ("TT", "FP"),
    "TT_BO": ("TT", "BO"),
    "PT": ("PT",),
    "LEFT_REAL": ("LEFT_REAL",),
    "AD": ("AD",),
    "Din": ("Din",),
    "LOOPPID": ("LOOPPID",),
}
# Alarm limit commands, as {(type, server): limit group}
LIMIT_COMMANDS = {
    ("TT", "FP"): "TT_FP",
    ("TT", "BO"): "TT_BO",
    ("PT", "BO"): "PT",
    ("LEFT", "BO"): "LEFT_REAL",
    ("AD", "AD"): "AD",
    ("Din", "BO"): "Din",
    ("LOOPPID_alarm", "BO"): "LOOPPID",
}


def follow(tree, path):
    """Return the item at `path` in a nested dictionary."""
    for key in path:
        tree = tree[key]
    return tree


def limit_tables(packet, group):
    """Return the (low, high, active) tables of an alarm group."""
    path = LIMIT_PATHS[group]
    data = follow(packet["data"], path)
    active = follow(packet["Active"], path)
    if group == "LOOPPID":
        return data["Alarm_LowLimit"], data["Alarm_HighLimit"], active
    return data["low"], data["high"], active


def float_to_words(value):
    """Split a 32-bit float into its (low, high) Modbus words."""
    return struct.unpack("<HH", struct.pack("<f", float(value)))


def int32_to_words(value):
    """Split a signed 32-bit integer into its (low, high) Modbus words."""
    return struct.unpack("<HH", struct.pack("<i", int(value)))


class PLC:
    """Modbus access to the instruments.

    `packet` holds the latest readings, alarm states and limits. It has the
    same layout as `instruments.DIC_PACK`, which is what the GUI expects.
    """

    def __init__(self, state):
        self.state = state
        self.packet = copy.deepcopy(inst.DIC_PACK)
        self.known_addresses = {
            address for table in inst.ADDRESS_TABLES.values() for address in table.values()
        }

        self.ni = self._connect("NI", config.NI_HOST)
        self.beckhoff = self._connect("Beckhoff", config.BECKHOFF_HOST)
        self.arduino = self._connect("Arduino", config.ARDUINO_HOST)
        time.sleep(1)  # let the connections settle

        self._load_alarm_limits()

    @staticmethod
    def _connect(name, host):
        client = ModbusTcpClient(host, port=config.MODBUS_PORT)
        try:
            logger.info("%s connected: %s", name, client.connect())
        except Exception:
            logger.exception("%s connection failed", name)
        return client

    def close(self):
        for client in (self.ni, self.beckhoff, self.arduino):
            client.close()

    def _load_alarm_limits(self):
        """Replace the default alarm limits with the saved configuration."""
        saved_low, saved_high, saved_active = load_limits()
        for group in LIMIT_PATHS:
            low, high, active = limit_tables(self.packet, group)
            for table, saved in ((low, saved_low), (high, saved_high), (active, saved_active)):
                table.update({pid: saved[pid] for pid in table if pid in saved})

        # Tells the GUI that the saved limits are ready to be displayed
        self.packet["Active"]["INI_CHECK"] = True
        self._publish()

    def _publish(self):
        with self.state.plc_lock:
            self.state.plc_data.update(self.packet)

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------

    def read_all(self):
        """Poll every device, then publish the new readings."""
        self._poll(
            "NI",
            self.ni,
            self._read_ni,
            self._clear_ni,
            alarm="National Instrument modbus is disconnected. Restarting...",
        )
        self._poll(
            "BO",
            self.beckhoff,
            self._read_beckhoff,
            self._clear_beckhoff,
            alarm="Beckhoff modbus is disconnected. Restarting...",
        )
        self._poll("AD", self.arduino, self._read_arduino, self._clear_arduino)
        self._publish()

    def _poll(self, name, client, read, clear, alarm=None):
        """Read one device, or reconnect and blank its readings if it is down."""
        if client.is_socket_open():
            try:
                read()
            except Exception:
                logger.exception("%s read failed", name)
            return

        try:
            client.connect()
            logger.info("%s reconnected", name)
        except Exception:
            logger.warning("%s reconnect failed, trying again", name)
        clear()
        if alarm:
            self.state.raise_alarm(f"{name} disconnection alarm", alarm)

    @staticmethod
    def _read_registers(client, address, count):
        response = client.read_holding_registers(address, count=count, unit=UNIT)
        return [response.getRegister(i) for i in range(count)]

    def _read_word(self, address):
        return self._read_registers(self.beckhoff, address, 1)[0]

    def _read_float_high_first(self, client, address):
        """Read a float from the NI or Arduino, which send the high word first."""
        high, low = self._read_registers(client, address, 2)
        return struct.unpack("<f", struct.pack("<HH", low, high))[0]

    def _read_double_word(self, address, number_format):
        """Read two Beckhoff registers, low word first, as one 32-bit number."""
        low, high = self._read_registers(self.beckhoff, address, 2)
        return struct.unpack(number_format, struct.pack(">HH", high, low))[0]

    def _read_float(self, address):
        return self._read_double_word(address, ">f")

    def _read_uint32(self, address):
        return self._read_double_word(address, ">I")

    def _read_bits(self, target, name, address, masks):
        """Read one status word and store each of its fields."""
        word = self._read_word(address)
        for field, mask in masks.items():
            target[field][name] = bool(word & mask)

    def _read_ni(self):
        values = self.packet["data"]["TT"]["FP"]["value"]
        for name, address in inst.TT_FP_ADDRESS.items():
            value = self._read_float_high_first(self.ni, address)
            values[name] = value + KELVIN_OFFSET if value < FP_MAX_VALID else value

    def _read_arduino(self):
        values = self.packet["data"]["AD"]["value"]
        for name, address in inst.AD_ADDRESS.items():
            ratio = self._read_float_high_first(self.arduino, address)
            values[name] = ratio / (ratio + 1) * 100 if ratio != -1 else -1

    def _read_beckhoff(self):
        data = self.packet["data"]

        for target, addresses in (
            (data["TT"]["BO"]["value"], inst.TT_BO_ADDRESS),
            (data["PT"]["value"], inst.PT_ADDRESS),
            (data["LEFT_REAL"]["value"], inst.LEFT_REAL_ADDRESS),
        ):
            for name, address in addresses.items():
                target[name] = self._read_float(address)

        for name, address in inst.VALVE_ADDRESS.items():
            self._read_bits(data["Valve"], name, address, VALVE_BITS)
        for name, address in inst.SWITCH_ADDRESS.items():
            self._read_bits(data["Switch"], name, address, SWITCH_BITS)
        for name, (address, position) in inst.DIN_ADDRESS.items():
            word = self._read_word(address)
            data["Din"]["value"][name] = bool(word & bit(position))

        for name, address in inst.LOOPPID_ADR_BASE.items():
            self._read_bits(data["LOOPPID"], name, address, LOOPPID_BITS)
            for field, offset in LOOPPID_FLOATS.items():
                data["LOOPPID"][field][name] = self._read_float(address + offset)
        for name, address in inst.LOOP2PT_ADR_BASE.items():
            self._read_bits(data["LOOP2PT"], name, address, LOOP2PT_BITS)
            for field, offset in LOOP2PT_FLOATS.items():
                data["LOOP2PT"][field][name] = self._read_float(address + offset)

        for name, address in inst.PROCEDURE_ADDRESS.items():
            self._read_bits(data["Procedure"], name, address, PROCEDURE_BITS)
            data["Procedure"]["EXIT"][name] = self._read_word(address + 1)

        for name, address in inst.INTLK_A_ADDRESS.items():
            self._read_bits(data["INTLK_A"], name, address, INTERLOCK_BITS)
            data["INTLK_A"]["SET"][name] = self._read_float(address + 2)
        for name, address in inst.INTLK_D_ADDRESS.items():
            self._read_bits(data["INTLK_D"], name, address, INTERLOCK_BITS)
        for name, address in inst.FLAG_ADDRESS.items():
            self._read_bits(data["FLAG"], name, address, FLAG_BITS)

        for name, address in inst.FF_ADDRESS.items():
            data["FF"][name] = self._read_uint32(address)
        for name, address in inst.PARAM_F_ADDRESS.items():
            data["PARA_F"][name] = self._read_float(address)
        for name, address in inst.PARAM_I_ADDRESS.items():
            data["PARA_I"][name] = self._read_word(address)
        for name, (address, position) in inst.PARAM_B_ADDRESS.items():
            data["PARA_B"][name] = bool(self._read_word(address) & bit(position))
        for name, address in inst.PARAM_T_ADDRESS.items():
            data["PARA_T"][name] = self._read_uint32(address)
        for name, address in inst.TIME_ADDRESS.items():
            data["TIME"][name] = self._read_uint32(address)

    # Placeholder readings while a device is disconnected

    def _clear_ni(self):
        values = self.packet["data"]["TT"]["FP"]["value"]
        values.update(dict.fromkeys(values, 0))

    def _clear_arduino(self):
        values = self.packet["data"]["AD"]["value"]
        values.update(dict.fromkeys(values, -1))

    def _clear_beckhoff(self):
        """Zero the Beckhoff readings. Loop modes and states keep their last value."""
        data = self.packet["data"]
        tables = [
            data["TT"]["BO"]["value"],
            data["PT"]["value"],
            data["LEFT_REAL"]["value"],
            data["Din"]["value"],
            *(data["Valve"][field] for field in VALVE_BITS),
            *(data["Switch"][field] for field in SWITCH_BITS),
            *(data["LOOPPID"][field] for field in (*LOOPPID_FLOATS, "Busy")),
            *(data["LOOP2PT"][field] for field in (*LOOP2PT_FLOATS, "Busy")),
            *(data["Procedure"][field] for field in ("Running", "INTLKD", "EXIT")),
            *(data["INTLK_A"][field] for field in INTERLOCK_BITS),
            *(data["INTLK_D"][field] for field in INTERLOCK_BITS),
            *(data["FLAG"][field] for field in FLAG_BITS),
            *(data[name] for name in ("FF", "PARA_F", "PARA_I", "PARA_B", "PARA_T")),
            data["TIME"],
        ]
        for table in tables:
            table.update(dict.fromkeys(table, 0))

    # ------------------------------------------------------------------
    # Writing
    # ------------------------------------------------------------------

    def _write_word(self, address, value):
        result = self.beckhoff.write_register(address, value=value, unit=UNIT)
        logger.info("Write %s to %s: %s", value, address, result)

    def _set_bits(self, address, mask):
        """Set bits in a control word and leave the others unchanged."""
        self._write_word(address, self._read_word(address) | mask)

    def _write_words(self, address, words):
        for offset, word in enumerate(words):
            self._write_word(address + offset, word)

    def _write_float(self, address, value):
        self._write_words(address, float_to_words(value))

    def _write_seconds(self, address, seconds):
        """Write a duration. The PLC stores times in milliseconds."""
        self._write_words(address, int32_to_words(float(seconds) * 1000))

    def execute(self, commands):
        """Send the pending GUI commands to the PLC, then clear them."""
        if "MAN_SET" in commands:
            self._restore_limits(commands["MAN_SET"])
        else:
            for name, command in commands.items():
                self._execute_one(name, command)
        commands.clear()

    def _execute_one(self, name, command):
        kind = command["type"]
        if "address" in command and command["address"] not in self.known_addresses:
            # The GUI and the daemon are not using the same address file
            raise ValueError(f"{name}: unknown address {command['address']}")

        if kind in ON_OFF_COMMANDS:
            mask = ON_OFF_COMMANDS[kind].get(command["operation"])
            if mask:
                self._set_bits(command["address"], mask)
        elif kind == "heater_para":
            self._set_heater_parameters(command)
        elif kind == "LOOP2PT_para":
            if command["operation"] in LOOP2PT_FLOATS:
                offset = LOOP2PT_FLOATS[command["operation"]]
                self._write_float(command["address"] + offset, command["value"]["SETPOINT"])
        elif (kind, command.get("server")) in LIMIT_COMMANDS:
            group = LIMIT_COMMANDS[kind, command["server"]]
            self._set_limits(group, name, command["operation"])
        elif command.get("server") == "BO":
            self._execute_beckhoff(kind, command)

    def _execute_beckhoff(self, kind, command):
        operation = command["operation"]

        if kind in ("INTLK_A", "INTLK_D"):
            if operation in INTERLOCK_COMMANDS:
                self._set_bits(command["address"], INTERLOCK_COMMANDS[operation])
            elif kind == "INTLK_A" and operation == "update":
                self._write_float(command["address"] + 2, command["value"])
        elif kind == "Procedure":
            for action, mask in PROCEDURE_COMMANDS.items():
                if operation[action]:
                    self._set_bits(command["address"], mask)
                    break
        elif kind == "Procedure_TS":
            self._run_thermosyphon(operation)
        elif kind == "Procedure_PC":
            self._run_pressure_cycle(operation)

    def _set_heater_parameters(self, command):
        if command["operation"] not in ("SET0", "SET1", "SET2", "SET3"):
            return
        address, value = command["address"], command["value"]
        self._write_float(address + LOOPPID_FLOATS[command["operation"]], value["SETPOINT"])
        self._write_float(address + LOOPPID_FLOATS["HI_LIM"], value["HI_LIM"])
        self._write_float(address + LOOPPID_FLOATS["LO_LIM"], value["LO_LIM"])

    def _run_thermosyphon(self, operation):
        if operation["RST_FF"]:
            self._set_bits(inst.FF_ADDRESS["TS_ADDREM_FF"], TRIGGER_BIT)
        if operation["update"]:
            self._write_word(inst.PARAM_I_ADDRESS["TS_SEL"], int(operation["SEL"]))
            self._write_float(inst.PARAM_F_ADDRESS["TS_ADDREM_MASS"], operation["ADDREM_MASS"])
            self._write_seconds(inst.PARAM_T_ADDRESS["TS_ADDREM_MAXTIME"], operation["MAXTIME"])

    def _run_pressure_cycle(self, operation):
        for field, flag in PRESSURE_CYCLE_TRIGGERS.items():
            if operation[field]:
                self._set_bits(inst.FF_ADDRESS[flag], TRIGGER_BIT)
        if operation["update"]:
            # TODO: the original code looked these addresses up without the
            # "PCYCLE_" prefix, which always failed. Writing pressure cycle
            # parameters from here has therefore never worked. Confirm the
            # intended addresses before implementing it.
            raise NotImplementedError("Pressure cycle parameters are not supported")

    # ------------------------------------------------------------------
    # Alarm limits
    # ------------------------------------------------------------------

    def _set_limits(self, group, name, operation):
        low, high, active = limit_tables(self.packet, group)
        active[name] = operation["Act"]
        if operation["Update"]:
            low[name] = operation["LowLimit"]
            high[name] = operation["HighLimit"]

    def _restore_limits(self, saved_packet):
        """Load a full set of alarm limits sent by the GUI."""
        for group in LIMIT_PATHS:
            tables = limit_tables(self.packet, group)
            for table, saved in zip(tables, limit_tables(saved_packet, group)):
                table.update(saved)
