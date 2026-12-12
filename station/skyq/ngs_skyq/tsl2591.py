# NEDAP Ground Station (NGS) · station/skyq/ngs_skyq/tsl2591.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The TSL2591 light sensor over Linux I2C, with no library beyond Python's own.

Facts (ams TSL2591 datasheet, Apr 2013; Adafruit's CircuitPython driver, read Dec 11, 2026, for the register map):
address 0x29; every register access is the command bit 0xA0 ORed with the register; ENABLE 0x00 (power on 0x01,
light sensing on 0x02); CONTROL 0x01 (gain in bits 4-5: 0x00 1x, 0x10 25x, 0x20 428x, 0x30 9876x; integration in bits
0-2: 0 for 100 ms to 5 for 600 ms); the ID at 0x12 reads 0x50; channel 0 (visible and infrared) at 0x14 and channel 1
(infrared) at 0x16, each two bytes, low byte first.

The bus uses the kernel's I2C_RDWR request, so a register is written and read back in one transaction with a
repeated start, as the sensor expects.
"""
import ctypes
import fcntl
import os
import time

ADDRESS = 0x29
COMMAND = 0xA0
ENABLE, CONTROL, DEVICE_ID, CHAN0, CHAN1 = 0x00, 0x01, 0x12, 0x14, 0x16
ID = 0x50
POWER_ON, SENSE_ON = 0x01, 0x02
GAINS = {1: 0x00, 25: 0x10, 428: 0x20, 9876: 0x30}
TIMES_MS = (100, 200, 300, 400, 500, 600)
MAX_COUNT_100MS = 36863
MAX_COUNT = 65535

I2C_RDWR = 0x0707
I2C_M_RD = 0x0001


class _Msg(ctypes.Structure):
    _fields_ = [('addr', ctypes.c_uint16), ('flags', ctypes.c_uint16), ('len', ctypes.c_uint16),
                ('buf', ctypes.POINTER(ctypes.c_uint8))]


class _RdWr(ctypes.Structure):
    _fields_ = [('msgs', ctypes.POINTER(_Msg)), ('nmsgs', ctypes.c_uint32)]


class LinuxI2C:
    """/dev/i2c-N (the camera's Pi: bus 1)."""

    def __init__(self, bus=1):
        self.fd = os.open(f'/dev/i2c-{bus}', os.O_RDWR)

    def close(self):
        os.close(self.fd)

    def _transfer(self, addr, parts):
        msgs = (_Msg * len(parts))()
        keep = []
        for i, (flags, data) in enumerate(parts):
            buf = (ctypes.c_uint8 * len(data))(*data)
            keep.append(buf)
            msgs[i] = _Msg(addr, flags, len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8)))
        fcntl.ioctl(self.fd, I2C_RDWR, _RdWr(msgs, len(parts)))
        return keep

    def write(self, addr, data):
        self._transfer(addr, [(0, bytes(data))])

    def write_read(self, addr, data, n):
        keep = self._transfer(addr, [(0, bytes(data)), (I2C_M_RD, bytes(n))])
        return bytes(keep[1])


class SensorError(RuntimeError):
    pass


class TSL2591:
    def __init__(self, bus, address=ADDRESS):
        self.bus, self.address = bus, address
        got = self._read8(DEVICE_ID)
        if got != ID:
            raise SensorError(f'no TSL2591 at 0x{address:02x} (its ID reads 0x{got:02x}, not 0x50): check the wiring')
        self.gain, self.time_ms = None, None

    def _read8(self, reg):
        return self.bus.write_read(self.address, [COMMAND | reg], 1)[0]

    def _read16(self, reg):
        lo, hi = self.bus.write_read(self.address, [COMMAND | reg], 2)
        return (hi << 8) | lo

    def _write8(self, reg, value):
        self.bus.write(self.address, [COMMAND | reg, value])

    def setup(self, gain=9876, time_ms=600):
        if gain not in GAINS or time_ms not in TIMES_MS:
            raise ValueError('gain 1, 25, 428 or 9876; time 100 to 600 ms in steps of 100')
        self._write8(ENABLE, POWER_ON | SENSE_ON)
        self._write8(CONTROL, GAINS[gain] | (time_ms // 100 - 1))
        self.gain, self.time_ms = gain, time_ms

    def read(self, sleep=time.sleep):
        """(channel 0, channel 1) after a full integration (the first reading after a change waits two)."""
        sleep(self.time_ms / 1000 * 1.2 + 0.05)
        return self._read16(CHAN0), self._read16(CHAN1)

    def off(self):
        self._write8(ENABLE, 0x00)


def max_count(time_ms):
    return MAX_COUNT_100MS if time_ms == 100 else MAX_COUNT
