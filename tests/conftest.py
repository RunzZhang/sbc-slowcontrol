"""Simulated Modbus devices, so the tests run without any hardware."""

import pytest

from slowcontrol import alarm_config, config, plc
from slowcontrol.shared import SharedState


class FakeResponse:
    def __init__(self, registers):
        self.registers = registers

    def getRegister(self, index):
        return self.registers[index]


class FakeModbusClient:
    """In-memory device. Registers that were never written read as zero."""

    def __init__(self, host, port):
        self.registers = {}
        self.writes = []
        self.is_open = True

    def connect(self):
        return self.is_open

    def close(self):
        self.is_open = False

    def is_socket_open(self):
        return self.is_open

    def read_holding_registers(self, address, count, unit):
        return FakeResponse([self.registers.get(address + i, 0) for i in range(count)])

    def write_register(self, address, value, unit):
        self.registers[address] = value
        self.writes.append((address, value))


@pytest.fixture
def state():
    return SharedState()


@pytest.fixture
def fake_hardware(monkeypatch, tmp_path):
    """Replace the Modbus devices and use a temporary alarm configuration."""
    monkeypatch.setattr(plc, "ModbusTcpClient", FakeModbusClient)
    monkeypatch.setattr(plc.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(config, "ALARM_CONFIG_PATH", tmp_path / "alarms.csv")
    alarm_config.write_defaults()
