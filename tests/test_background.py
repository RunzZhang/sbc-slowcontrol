import struct

import pytest
import SBC_env as env


def words_to_float(word1, word2):
    return struct.unpack("<f", struct.pack("<HH", word1, word2))[0]


# 1.2 and 3.4 could not be written before the fix in float_to_2words
@pytest.mark.parametrize("value", [0, 1.2, 3.4, -40.55, 248.123])
def test_float_to_2words(plc, value):
    assert words_to_float(*plc.float_to_2words(value)) == pytest.approx(value)


def test_read_pressure(plc):
    address = env.PT_ADDRESS["PT1325"]
    word1, word2 = plc.float_to_2words(25.5)
    plc.Client_BO.registers[address] = word1
    plc.Client_BO.registers[address + 1] = word2
    plc.ReadAll()
    assert plc.plc_data["data"]["PT"]["value"]["PT1325"] == 25.5


@pytest.mark.parametrize("operation, expected", [("OPEN", 0b010010), ("CLOSE", 0b010100)])
def test_valve_command_keeps_other_bits(plc, operation, expected):
    address = env.VALVE_ADDRESS["PV1344"]
    plc.Client_BO.registers[address] = 0b010000
    plc.write_data({"PV1344": {"type": "valve", "address": address, "operation": operation}})
    assert plc.Client_BO.writes == [(address, expected)]


def test_unknown_address_is_rejected(plc):
    with pytest.raises(ValueError):
        plc.write_data({"PV1344": {"type": "valve", "address": 1, "operation": "OPEN"}})
    assert plc.Client_BO.writes == []


@pytest.mark.parametrize("value, alarm", [(9, True), (15, False), (21, True)])
def test_pressure_alarm(plc, value, alarm):
    plc.PT_Activated["PT1325"] = True
    plc.PT_LowLimit["PT1325"] = 10
    plc.PT_HighLimit["PT1325"] = 20
    plc.PT_dic["PT1325"] = value
    plc.check_PT_alarm("PT1325")
    assert plc.PT_Alarm["PT1325"] is alarm


def test_inactive_instrument_has_no_alarm(plc):
    plc.PT_Activated["PT1325"] = False
    plc.PT_dic["PT1325"] = 1e6
    plc.check_PT_alarm("PT1325")
    assert plc.PT_Alarm["PT1325"] is False
