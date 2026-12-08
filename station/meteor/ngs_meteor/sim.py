# NEDAP Ground Station (NGS) · station/meteor/ngs_meteor/sim.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Our own Meteor-M LRPT transmitter above the frames, for tests: space packets, and VCDUs carrying them end to end
with the first-header pointer set as packets.py reads it (the layout is in packets.py's opening comment)."""
from . import packets as P


def space_packet(apid, seq, data, flags=3):
    """A space packet: version 0, type 0, secondary header present, then the data (at least one byte)."""
    if not data:
        raise ValueError('a packet carries at least one byte')
    h = bytes([0x08 | (apid >> 8), apid & 0xFF, (flags << 6) | ((seq >> 8) & 0x3F), seq & 0xFF])
    return h + (len(data) - 1).to_bytes(2, 'big') + bytes(data)


def vcdu(vcid, counter, pointer, zone, spacecraft=0):
    if len(zone) != P.ZONE:
        raise ValueError('the zone is 882 bytes')
    head = bytes([0x40 | (spacecraft >> 2), ((spacecraft & 3) << 6) | vcid]) + counter.to_bytes(3, 'big') + b'\0'
    return head + b'\0\0' + bytes([pointer >> 8, pointer & 0xFF]) + bytes(zone)


def vcdus(packet_list, vcid=5, counter=0, fill=b'\x55'):
    """VCDUs carrying the packets end to end (the last zone filled out), with the first-header pointer of each."""
    stream, starts = b'', []
    for p in packet_list:
        starts.append(len(stream))
        stream += p
    out = []
    k = 0
    for z0 in range(0, len(stream), P.ZONE):
        zone = stream[z0:z0 + P.ZONE]
        zone += fill * (P.ZONE - len(zone))
        while k < len(starts) and starts[k] < z0:
            k += 1
        pointer = starts[k] - z0 if k < len(starts) and starts[k] < z0 + P.ZONE else P.NO_HEADER
        out.append(vcdu(vcid, (counter + len(out)) % (1 << 24), pointer, zone))
    return out
