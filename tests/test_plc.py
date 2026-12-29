import struct

import pytest

from slowcontrol import instruments as inst
from slowcontrol.plc import PLC, float_to_words


def words_to_float(low, high):
    return struct.unpack("<f", struct.pack("<HH", low, high))[0]


@pytest.fixture
def plc(state, fake_hardware):
    return PLC(state)


def set_float(client, address, value):
    client.registers[address], client.registers[address + 1] = float_to_words(value)


@pytest.mark.parametrize("value", [0, 1.2, 3.4, -40.55, 248.123, 1e6])
def test_float_round_trip(value):
    assert words_to_float(*float_to_words(value)) == pytest.approx(value)


def test_reads_pressure(plc, state):
    set_float(plc.beckhoff, inst.PT_ADDRESS["PT1325"], 25.5)
    plc.read_all()
    assert state.plc_data["data"]["PT"]["value"]["PT1325"] == 25.5


def test_fieldpoint_temperature_is_converted_to_kelvin(plc, state):
    low, high = float_to_words(-100)
    address = inst.TT_FP_ADDRESS["TT2420"]
    plc.ni.registers[address], plc.ni.registers[address + 1] = high, low  # high word first
    plc.read_all()
    assert state.plc_data["data"]["TT"]["FP"]["value"]["TT2420"] == pytest.approx(173.15)


def test_valve_status_bits(plc, state):
    plc.beckhoff.registers[inst.VALVE_ADDRESS["PV1344"]] = 0b001001  # open and interlocked
    plc.read_all()
    valve = state.plc_data["data"]["Valve"]
    assert valve["OUT"]["PV1344"] is True
    assert valve["INTLKD"]["PV1344"] is True
    assert valve["ERR"]["PV1344"] is False


def test_disconnected_device_raises_alarm(plc, state):
    plc.beckhoff.is_open = False
    plc.read_all()
    assert "BO disconnection alarm" in state.alarms
    assert "NI disconnection alarm" not in state.alarms


@pytest.mark.parametrize("operation, expected", [("OPEN", 0b010010), ("CLOSE", 0b010100)])
def test_valve_command_keeps_other_bits(plc, operation, expected):
    address = inst.VALVE_ADDRESS["PV1344"]
    plc.beckhoff.registers[address] = 0b010000
    plc.execute({"PV1344": {"type": "valve", "address": address, "operation": operation}})
    assert plc.beckhoff.writes == [(address, expected)]


def test_unknown_operation_writes_nothing(plc):
    plc.execute(
        {
            "PV1344": {
                "type": "valve",
                "address": inst.VALVE_ADDRESS["PV1344"],
                "operation": "EXPLODE",
            }
        }
    )
    assert plc.beckhoff.writes == []


def test_heater_setpoint(plc):
    base = inst.LOOPPID_ADR_BASE["HTR6225"]
    value = {"SETPOINT": 1.2, "HI_LIM": 50, "LO_LIM": 5}
    plc.execute(
        {"HTR6225": {"type": "heater_para", "address": base, "operation": "SET1", "value": value}}
    )
    registers = plc.beckhoff.registers
    assert words_to_float(registers[base + 12], registers[base + 13]) == pytest.approx(1.2)
    assert words_to_float(registers[base + 6], registers[base + 7]) == 50
    assert words_to_float(registers[base + 8], registers[base + 9]) == 5


def test_commands_are_cleared_after_execution(plc):
    commands = {
        "PV1344": {"type": "valve", "address": inst.VALVE_ADDRESS["PV1344"], "operation": "OPEN"}
    }
    plc.execute(commands)
    assert commands == {}


def test_command_for_an_unknown_address_is_rejected(plc):
    with pytest.raises(ValueError):
        plc.execute({"PV1344": {"type": "valve", "address": 1, "operation": "OPEN"}})
    assert plc.beckhoff.writes == []


def test_load_addresses(tmp_path, monkeypatch):
    tables = {"PT_ADDRESS": {"PT1325": 0}, "DIN_ADDRESS": {"LS3338": (0, 0)}}
    monkeypatch.setattr(inst, "ADDRESS_TABLES", tables)
    path = tmp_path / "addresses.json"

    path.write_text('{"PT_ADDRESS": {"PT1325": 7}, "DIN_ADDRESS": {"LS3338": [8, 3]}}')
    inst.load_addresses(path)
    assert tables == {"PT_ADDRESS": {"PT1325": 7}, "DIN_ADDRESS": {"LS3338": (8, 3)}}

    path.write_text('{"PT_ADDRESS": {"PT1325": 7}}')
    with pytest.raises(ValueError):
        inst.load_addresses(path)
