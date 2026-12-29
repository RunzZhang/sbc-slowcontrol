"""Simulated Modbus devices, so the tests run without any hardware."""

import threading

import pytest
import SBC_alarm_autoload
import SBC_background


class FakeResponse:
    def __init__(self, registers):
        self.registers = registers

    def getRegister(self, index):
        return self.registers[index]


class FakeModbusClient:
    """Registers that were never written read as zero."""

    def __init__(self, host, port):
        self.registers = {}
        self.writes = []

    def connect(self):
        return True

    def close(self):
        pass

    def is_socket_open(self):
        return True

    def read_holding_registers(self, address, count, unit):
        return FakeResponse([self.registers.get(address + i, 0) for i in range(count)])

    def write_register(self, address, value, unit):
        self.registers[address] = value
        self.writes.append((address, value))


@pytest.fixture
def plc(monkeypatch, tmp_path):
    """UpdatePLC connected to simulated devices, with the default alarm limits."""
    original_init = SBC_alarm_autoload.Alarm_Setting.__init__

    def init(self):
        original_init(self)
        self.fulladdress = str(tmp_path / "alarms.csv")

    monkeypatch.setattr(SBC_alarm_autoload.Alarm_Setting, "__init__", init)
    monkeypatch.setattr(SBC_background, "ModbusTcpClient", FakeModbusClient)
    monkeypatch.setattr(SBC_background.time, "sleep", lambda seconds: None)
    SBC_alarm_autoload.Alarm_Setting().write()

    return SBC_background.UpdatePLC(
        plc_data={},
        plc_lock=threading.Lock(),
        command_data={},
        command_lock=threading.Lock(),
        alarm_stack={},
        alarm_lock=threading.Lock(),
        global_time={},
        timelock=threading.Lock(),
    )
