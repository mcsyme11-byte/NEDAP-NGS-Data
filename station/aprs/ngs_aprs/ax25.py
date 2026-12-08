# NEDAP Ground Station (NGS) · station/aprs/ngs_aprs/ax25.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""AX.25 frames as APRS uses them, written for NGS from the AX.25 link-layer protocol (version 2.2) and the APRS
protocol reference (APRS101): the frame check sequence, HDLC framing with bit stuffing, NRZI, and the address field.

Layout of an APRS frame (between flags):
  destination (7 bytes) · source (7) · up to 8 digipeaters (7 each) · control 0x03 · PID 0xF0 · information · FCS (2)
An address is 6 characters, each shifted left one bit, then a byte holding the SSID (bits 1-4), the "has been
repeated" bit (bit 7, digipeaters only) and, in bit 0, a 1 on the last address. Bytes go out least significant bit
first; the FCS is sent low byte first.
"""
from dataclasses import dataclass, field

FLAG = 0x7E
MIN_FRAME = 2 * 7 + 2 + 2              # two addresses, control, PID, FCS: the shortest UI frame
MAX_FRAME = 330                        # exactly: 10 addresses (70), control, PID, 256 information bytes, FCS (2)
CALL_CHARS = set('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ')


# --- frame check sequence: CRC-16/X.25 (ISO 3309), reflected polynomial 0x8408, start 0xFFFF, end XOR 0xFFFF ----

def _fcs_table():
    t = []
    for b in range(256):
        c = b
        for _ in range(8):
            c = (c >> 1) ^ 0x8408 if c & 1 else c >> 1
        t.append(c)
    return t


_FCS = _fcs_table()


def fcs(data):
    """The 16-bit frame check sequence of the bytes."""
    c = 0xFFFF
    for b in data:
        c = (c >> 8) ^ _FCS[(c ^ b) & 0xFF]
    return c ^ 0xFFFF


def with_fcs(data):
    f = fcs(data)
    return bytes(data) + bytes([f & 0xFF, f >> 8])


def fcs_ok(frame):
    """True if the last two bytes are the right check sequence for the rest (sent low byte first)."""
    return len(frame) >= 2 and fcs(frame[:-2]) == frame[-2] | (frame[-1] << 8)


# --- addresses and frames --------------------------------------------------------------------------------------

def encode_address(call, ssid=0, last=False, repeated=False, command=False):
    call = call.upper()
    if not 1 <= len(call) <= 6 or not set(call) <= CALL_CHARS - {' '}:
        raise ValueError(f'not a callsign: {call!r}')
    if not 0 <= ssid <= 15:
        raise ValueError('SSID must be 0..15')
    out = bytes((ord(c) << 1) for c in call.ljust(6))
    top = 0x80 if (repeated or command) else 0       # bit 7: "has been repeated" (digipeater), or the C bit
    return out + bytes([0x60 | top | (ssid << 1) | (1 if last else 0)])


def _decode_address(b7):
    if any(c & 1 for c in b7[:6]):
        raise ValueError('address character with its low bit set')
    call = ''.join(chr(c >> 1) for c in b7[:6])
    if not set(call) <= CALL_CHARS:
        raise ValueError('address holds a character that is not A-Z, 0-9 or space')
    call = call.rstrip(' ')
    if not call or ' ' in call:
        raise ValueError('empty callsign, or a space inside one')
    s = b7[6]
    return call, (s >> 1) & 0x0F, bool(s & 0x80), bool(s & 1)


@dataclass(frozen=True)
class Frame:
    destination: str
    source: str
    path: tuple = field(default_factory=tuple)      # digipeaters, e.g. ('ARISS', 'WIDE2-1*')
    info: bytes = b''
    control: int = 0x03
    pid: int = 0xF0

    def tnc2(self):
        """The usual text form, 'SOURCE>DEST,PATH:information' (for the station's own log only)."""
        head = f'{self.source}>{self.destination}' + ''.join(',' + p for p in self.path)
        return head + ':' + printable(self.info)


def printable(info):
    """The information field as one line of text: bytes 0x20-0x7E as they are, every other byte as <0xNN> (so a
    newline or a terminal escape in a received frame can neither split the line nor reach the terminal)."""
    return ''.join(chr(b) if 0x20 <= b <= 0x7E else f'<0x{b:02x}>' for b in info)


def _name(call, ssid):
    return call if ssid == 0 else f'{call}-{ssid}'


def _split(name):
    call, _, ssid = name.rstrip('*').partition('-')
    return call, int(ssid) if ssid else 0


def build(source, destination, info, path=(), control=0x03, pid=0xF0):
    """The bytes of a frame (without FCS). Names may carry an SSID ('NA1SS-6'); a digipeater ending in '*' has
    repeated the frame."""
    out = encode_address(*_split(destination), command=True)          # AX.25 2.2: a command sets C on the destination
    out += encode_address(*_split(source), last=not path)
    for k, p in enumerate(path):
        out += encode_address(*_split(p), last=k == len(path) - 1, repeated=p.endswith('*'))
    return out + bytes([control, pid]) + bytes(info)


def parse(frame):
    """A Frame from bytes with their FCS already checked and removed. Raises ValueError if it is not a valid
    AX.25 UI frame; this strictness is what keeps noise that happens to pass the FCS from being taken for a frame."""
    if not MIN_FRAME - 2 <= len(frame) <= MAX_FRAME - 2:              # the FCS is already removed
        raise ValueError('wrong length')
    addrs = []
    pos = 0
    while True:
        if pos + 7 > len(frame):
            raise ValueError('address field never ends')
        call, ssid, rep, last = _decode_address(frame[pos:pos + 7])
        addrs.append((call, ssid, rep))
        pos += 7
        if last:
            break
        if len(addrs) == 10:
            raise ValueError('more than 8 digipeaters')
    if len(addrs) < 2 or pos + 2 > len(frame):
        raise ValueError('too short')
    control, pid = frame[pos], frame[pos + 1]
    if control != 0x03:
        raise ValueError('not a UI frame')
    path = tuple(_name(c, s) + ('*' if r else '') for c, s, r in addrs[2:])
    return Frame(destination=_name(*addrs[0][:2]), source=_name(*addrs[1][:2]), path=path,
                 info=bytes(frame[pos + 2:]), control=control, pid=pid)


# --- bits on the line: HDLC flags, bit stuffing, NRZI ----------------------------------------------------------

def hdlc_bits(frame_with_fcs, flags_before=8, flags_after=2):
    """The bit sequence of one frame: flags, the frame least significant bit first with a 0 stuffed after every
    five 1s, flags. (Flags themselves are never stuffed.)"""
    flag = [(FLAG >> i) & 1 for i in range(8)]
    out = flag * flags_before
    ones = 0
    for byte in frame_with_fcs:
        for i in range(8):
            bit = (byte >> i) & 1
            out.append(bit)
            ones = ones + 1 if bit else 0
            if ones == 5:
                out.append(0)
                ones = 0
    return out + flag * flags_after


def nrzi_encode(bits, level=1):
    """NRZI as AX.25 uses it: a 0 changes the tone, a 1 keeps it. Returns the line levels (1 = mark, 0 = space)."""
    out = []
    for b in bits:
        if b == 0:
            level ^= 1
        out.append(level)
    return out


class Deframer:
    """Takes received bits (already NRZI-decoded), one at a time, and returns each complete frame whose FCS checks,
    as bytes without the FCS. Seven 1s in a row abort a frame; a frame not a whole number of bytes is dropped."""

    def __init__(self):
        self.ones = 0
        self.bits = []
        self.in_frame = False
        self.stats = {'fcs_good': 0, 'fcs_bad': 0, 'too_long': 0}

    def push(self, bit):
        """Returns the frame bytes (without FCS) when a flag closes a good frame, else None."""
        if bit:
            self.ones += 1
            if self.ones >= 7:                             # abort, or idle 1s: no frame
                self.in_frame = False
                self.bits = []
            elif self.in_frame:
                self._collect(1)
            return None
        ones, self.ones = self.ones, 0
        if ones == 6:                                      # 01111110: a flag
            out = self._close()
            self.in_frame = True
            self.bits = []
            return out
        if ones == 5:                                      # a stuffed 0: drop it
            return None
        if self.in_frame:
            self._collect(0)
        return None

    def _collect(self, bit):
        self.bits.append(bit)
        if len(self.bits) > 8 * MAX_FRAME + 7:              # longer than any frame (plus a closing flag): give up
            self.in_frame = False
            self.bits = []
            self.stats['too_long'] += 1

    def _close(self):
        if not self.in_frame:
            return None
        # The closing flag is 0 1 1 1 1 1 1 0. Its first 0 and six 1s were collected before it could be known as a
        # flag (its last 0 was not), so the frame is everything collected except those seven bits.
        bits = self.bits[:-7]
        if len(bits) < 8 * MIN_FRAME or len(bits) % 8 or len(bits) > 8 * MAX_FRAME:
            return None
        data = bytes(sum(bits[i * 8 + k] << k for k in range(8)) for i in range(len(bits) // 8))
        if not fcs_ok(data):
            self.stats['fcs_bad'] += 1
            return None
        self.stats['fcs_good'] += 1
        return data[:-2]
