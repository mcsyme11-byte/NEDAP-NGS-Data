# NEDAP Ground Station (NGS) · station/adsb/ngs_adsb/modes.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Mode S messages: the checksum, repairing one wrong bit, and the ADS-B fields the station uses.

Written for NGS from the message formats as described in J. Sun, "The 1090 Megahertz Riddle" (2nd ed., TU Delft
OPEN Publishing, 2021; read, not copied). Messages are bytes: 7 bytes (56 bits, short) or 14 bytes (112 bits, long).
Bit numbers in comments count from 1 at the most significant bit, as the standard does.
"""
import math

POLY = 0xFFF409                                       # the Mode S CRC generator (24 bits, with x^24 implied)
DF_LONG = {16, 17, 18, 19, 20, 21, 22, 24}            # downlink formats of 112 bits (DF 24 and up are all long)


def length_bits(df):
    return 112 if df >= 16 else 56


def _crc_table():
    table = []
    for byte in range(256):
        c = byte << 16
        for _ in range(8):
            c = ((c << 1) ^ POLY) if c & 0x800000 else (c << 1)
            c &= 0xFFFFFF
        table.append(c)
    return table


_TABLE = _crc_table()


def crc(data):
    """The 24-bit remainder of the data (all bytes given) divided by the generator."""
    c = 0
    for b in data:
        c = ((c << 8) & 0xFFFFFF) ^ _TABLE[((c >> 16) ^ b) & 0xFF]
    return c


def syndrome(msg):
    """The checksum of the data bits XOR the 24 parity bits: 0 for a correct DF 11/17/18 message."""
    return crc(msg[:-3]) ^ int.from_bytes(msg[-3:], 'big')


def with_parity(data):
    """Append the 24 parity bits to the data bytes (used by our transmitter)."""
    return bytes(data) + crc(data).to_bytes(3, 'big')


def syndromes_array(msgs):
    """Syndromes of many messages at once: msgs is a (count, nbytes) uint8 array (all 7 or all 14 bytes)."""
    import numpy as np
    table = np.array(_TABLE, dtype=np.int64)
    c = np.zeros(msgs.shape[0], dtype=np.int64)
    for i in range(msgs.shape[1] - 3):
        c = ((c << 8) & 0xFFFFFF) ^ table[((c >> 16) ^ msgs[:, i]) & 0xFF]
    parity = (msgs[:, -3].astype(np.int64) << 16) | (msgs[:, -2].astype(np.int64) << 8) | msgs[:, -1]
    return c ^ parity


def bit_syndromes(nbits):
    """The syndrome each single wrong bit causes, for bits 0..nbits-1 (the code is linear: errors add by XOR)."""
    out = []
    for i in range(nbits):
        m = bytearray(nbits // 8)
        m[i // 8] = 0x80 >> (i % 8)
        out.append(syndrome(bytes(m)))
    return out


def _single_bit_syndromes(nbits):
    """Syndrome of a message whose only error is bit i (the code is linear, so this table repairs one bit)."""
    out = {}
    nbytes = nbits // 8
    for i in range(5, nbits):                         # never 'repair' the downlink-format bits 1-5
        m = bytearray(nbytes)
        m[i // 8] = 0x80 >> (i % 8)
        out[syndrome(bytes(m))] = i
    return out


_FIX = {112: _single_bit_syndromes(112), 56: _single_bit_syndromes(56)}


def repair_one_bit(msg):
    """Return (message, bit) with one wrong bit repaired, or (None, None) if one bit cannot explain the error.
    Used only for DF 17/18, whose parity is the plain checksum."""
    s = syndrome(msg)
    if s == 0:
        return msg, None
    i = _FIX[len(msg) * 8].get(s)
    if i is None:
        return None, None
    m = bytearray(msg)
    m[i // 8] ^= 0x80 >> (i % 8)
    return bytes(m), i


def df(msg):
    d = msg[0] >> 3
    return 24 if d >= 24 else d


def icao(msg):
    """The aircraft address. In DF 11/17/18 it is bytes 2-4; in DF 0/4/5/16/20/21 it is hidden in the parity
    (parity = checksum XOR address), so it is recovered and must be confirmed by an address already heard."""
    if df(msg) in (11, 17, 18):
        return int.from_bytes(msg[1:4], 'big')
    return syndrome(msg)


def me(msg):
    """The 56-bit ADS-B message field (bits 33-88) of a DF 17/18 message, as an integer."""
    return int.from_bytes(msg[4:11], 'big')


def bits(value, start, length, width=56):
    """Bits start..start+length-1 (counted from 1 at the left) of a width-bit integer."""
    return (value >> (width - start - length + 1)) & ((1 << length) - 1)


def typecode(msg):
    return bits(me(msg), 1, 5)


CHARSET = '#ABCDEFGHIJKLMNOPQRSTUVWXYZ##### ###############0123456789######'


def callsign(msg):
    """TC 1-4: the flight's callsign (8 characters, trailing spaces removed) and the emitter category."""
    m = me(msg)
    text = ''.join(CHARSET[bits(m, 9 + 6 * k, 6)] for k in range(8))
    return text.rstrip(' '), bits(m, 6, 3)            # an invalid character stays visible as '#'



def _gray_to_binary(g):
    n = 0
    while g:
        n ^= g
        g >>= 1
    return n


def gillham_altitude(c1, a1, c2, a2, c4, a4, b1, b2, d2, b4, d4):
    """Altitude in feet from the old 100-ft Gillham (Mode C) code, or None if the code is not valid."""
    # 500-ft steps: the Gray code D2 D4 A1 A2 A4 B1 B2 B4 (D1 is never sent); 100-ft steps: C1 C2 C4
    n500 = _gray_to_binary((d2 << 7) | (d4 << 6) | (a1 << 5) | (a2 << 4) | (a4 << 3) | (b1 << 2) | (b2 << 1) | b4)
    n100 = _gray_to_binary((c1 << 2) | (c2 << 1) | c4)
    if n100 in (0, 5, 6):
        return None
    if n100 == 7:
        n100 = 5
    if n500 % 2:
        n100 = 6 - n100
    alt = n500 * 500 + n100 * 100 - 1300
    return alt if alt >= -1200 else None


def altitude_12(code):
    """The 12-bit altitude of an airborne position message (TC 9-18), in feet, or None if not available."""
    if code == 0:
        return None
    if code & 0x010:                                  # Q bit (the 8th of 12): 25-ft steps
        n = ((code & 0xFE0) >> 1) | (code & 0x00F)
        return n * 25 - 1000
    b = [(code >> (11 - k)) & 1 for k in range(12)]   # C1 A1 C2 A2 C4 A4 B1 Q B2 D2 B4 D4
    return gillham_altitude(b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[8], b[9], b[10], b[11])


def airborne_position(msg):
    """TC 9-18 and 20-22: (altitude, odd_frame, lat_cpr, lon_cpr). The altitude is barometric in feet for
    TC 9-18, GNSS height in metres for TC 20-22 (None if not available); CPR values are 0..1."""
    m = me(msg)
    tc = bits(m, 1, 5)
    code = bits(m, 9, 12)
    if 9 <= tc <= 18:
        alt = altitude_12(code)
    else:
        alt = code if code else None
    return alt, bits(m, 22, 1), bits(m, 23, 17) / 131072.0, bits(m, 40, 17) / 131072.0


def velocity(msg):
    """TC 19: a dict with 'subtype' and either ground speed (kt) and track (deg, from true north) for subtypes 1-2,
    or airspeed (kt), its kind ('TAS' or 'IAS') and heading (deg) for subtypes 3-4; and vertical rate (ft/min).
    A value the aircraft did not send is None."""
    m = me(msg)
    st = bits(m, 6, 3)
    scale = 4 if st in (2, 4) else 1                  # subtypes 2 and 4: supersonic, steps of 4 kt
    out = {'subtype': st}
    if st in (1, 2):
        vew, vns = bits(m, 15, 10), bits(m, 26, 10)
        if vew and vns:
            vx = (vew - 1) * scale * (-1 if bits(m, 14, 1) else 1)       # + east
            vy = (vns - 1) * scale * (-1 if bits(m, 25, 1) else 1)       # + north
            out['ground_speed'] = math.hypot(vx, vy)
            out['track'] = math.degrees(math.atan2(vx, vy)) % 360.0
        else:
            out['ground_speed'] = out['track'] = None
    elif st in (3, 4):
        out['heading'] = bits(m, 15, 10) * 360.0 / 1024.0 if bits(m, 14, 1) else None
        a = bits(m, 26, 10)
        out['airspeed'] = (a - 1) * scale if a else None
        out['airspeed_type'] = 'TAS' if bits(m, 25, 1) else 'IAS'
    vr = bits(m, 38, 9)
    out['vertical_rate'] = (vr - 1) * 64 * (-1 if bits(m, 37, 1) else 1) if vr else None
    return out


# --- Compact Position Reporting (CPR): from a pair of even and odd messages to a position -----------------------

NZ = 15


def nl(lat):
    """The number of longitude zones at a latitude (the standard's NL function)."""
    if lat == 0:
        return 59
    if abs(lat) == 87:
        return 2
    if abs(lat) > 87:
        return 1
    a = 1 - math.cos(math.pi / (2 * NZ))
    b = math.cos(math.pi / 180.0 * abs(lat)) ** 2
    return int(math.floor(2 * math.pi / math.acos(1 - a / b)))


def cpr_global(even, odd, even_is_newer):
    """Position from an even and an odd airborne message (each (lat_cpr, lon_cpr), 0..1), sent less than 10 s apart.
    Returns (lat, lon) in degrees, or None when the two lie in different longitude zones (wait for a new pair)."""
    lat_e_cpr, lon_e_cpr = even
    lat_o_cpr, lon_o_cpr = odd
    d_e, d_o = 360.0 / (4 * NZ), 360.0 / (4 * NZ - 1)
    j = math.floor(59 * lat_e_cpr - 60 * lat_o_cpr + 0.5)
    lat_e = d_e * (j % 60 + lat_e_cpr)
    lat_o = d_o * (j % 59 + lat_o_cpr)
    lat_e -= 360.0 if lat_e >= 270.0 else 0.0
    lat_o -= 360.0 if lat_o >= 270.0 else 0.0
    if abs(lat_e) > 90.0 or abs(lat_o) > 90.0:      # not a pair from one aircraft (or a damaged one)
        return None
    if nl(lat_e) != nl(lat_o):
        return None
    lat = lat_e if even_is_newer else lat_o
    n = nl(lat)
    m = math.floor(lon_e_cpr * (n - 1) - lon_o_cpr * n + 0.5)
    if even_is_newer:
        ni = max(n, 1)
        lon = 360.0 / ni * (m % ni + lon_e_cpr)
    else:
        ni = max(n - 1, 1)
        lon = 360.0 / ni * (m % ni + lon_o_cpr)
    if lon >= 180.0:
        lon -= 360.0
    return lat, lon


def cpr_local(cpr, odd, ref_lat, ref_lon):
    """Position from one airborne message and a reference within 180 NM (for example the station, which is read
    from the local settings only). Returns (lat, lon) in degrees."""
    lat_cpr, lon_cpr = cpr

    def zone(ref, d, frac):
        # the zone index k and the remainder come from one floor, so they always agree (no float mismatch on a
        # zone boundary); the nearest zone whose CPR fraction matches is chosen
        k = math.floor(ref / d)
        return k + math.floor((ref - k * d) / d - frac + 0.5)

    d_lat = 360.0 / (4 * NZ - odd)
    lat = d_lat * (zone(ref_lat, d_lat, lat_cpr) + lat_cpr)
    n = nl(lat) - odd
    d_lon = 360.0 / n if n > 0 else 360.0
    lon = d_lon * (zone(ref_lon, d_lon, lon_cpr) + lon_cpr)
    lon = (lon + 180.0) % 360.0 - 180.0
    return lat, lon
