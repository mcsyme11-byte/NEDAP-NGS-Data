# NEDAP Ground Station (NGS) · station/meteor/ngs_meteor/packets.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Space packets from Meteor-M LRPT frames, written for NGS from the CCSDS AOS and space packet formats as Meteor uses
them (ccsds-meteor-lrpt-receiver's signal-spec.md, read from SatDump 1.2.2; the CGMS LRPT/AHRPT Global Specification,
section 4; to confirm on the station's own recordings).

The 892 data bytes of a CADU are one VCDU:
  bytes 0-5    VCDU primary header: version (2 bits), spacecraft (8), virtual channel (6), counter (24), replay flag
  bytes 6-7    insert zone (unused)
  bytes 8-9    M_PDU header: 5 spare bits, then the first-header pointer (11 bits): where in the packet zone the first
               packet header starts; 2047 = none starts in this VCDU
  bytes 10-891 the packet zone (882 bytes), carrying space packets end to end; a packet (and even its header) may
               continue into the next VCDU of the same virtual channel.
A space packet: a 6-byte header (version 3 bits, type, secondary-header flag, APID 11 bits, sequence flags 2 bits,
sequence count 14 bits, length 16 bits = data bytes - 1), then its data.

The MSU-MR imager's packets are on virtual channel 5. Unlike SatDump, this demultiplexer is strict, so a lost VCDU
can never splice two packets together: a gap in the VCDU counter, a first-header pointer that disagrees with the
length of the packet in progress, or a pointer outside the zone drops the packet in progress.
"""
from dataclasses import dataclass

ZONE = 882                           # Meteor: after a 2-byte insert zone
INSERT_ZONE = 2                      # GOES has none (its zone is then 884 bytes): insert_zone=0
NO_HEADER = 2047
IDLE_APID = 2047


@dataclass
class Vcdu:
    version: int
    spacecraft: int
    vcid: int
    counter: int
    replay: bool
    pointer: int
    zone: bytes


@dataclass
class Packet:
    apid: int
    seq_flags: int
    seq: int
    data: bytes                      # the data field (secondary header included)


def parse_vcdu(data, insert_zone=INSERT_ZONE):
    """A VCDU's fields; insert_zone is 2 for Meteor and 0 for GOES."""
    d = bytes(data)
    if len(d) != 892:
        raise ValueError('a VCDU is 892 bytes')
    m = 6 + insert_zone                              # where the M_PDU header starts
    return Vcdu(version=d[0] >> 6, spacecraft=((d[0] & 0x3F) << 2) | (d[1] >> 6), vcid=d[1] & 0x3F,
                counter=int.from_bytes(d[2:5], 'big'), replay=bool(d[5] & 0x80),
                pointer=((d[m] & 0x07) << 8) | d[m + 1], zone=d[m + 2:])


def parse_header(h):
    """(version, APID, sequence flags, sequence count, data length) from a 6-byte packet header."""
    return (h[0] >> 5, ((h[0] & 0x07) << 8) | h[1], h[2] >> 6, ((h[2] & 0x3F) << 8) | h[3],
            int.from_bytes(h[4:6], 'big') + 1)


class Demux:
    """VCDUs in (only those whose Reed-Solomon correction succeeded), packets of one virtual channel out."""

    def __init__(self, vcid=5):
        self.vcid = vcid
        self.partial = None              # bytes of the packet in progress (header included), or None
        self.last_counter = None
        self.stats = {'vcdus': 0, 'packets': 0, 'dropped': 0, 'gaps': 0, 'bad_pointer': 0}

    def process(self, vcdu):
        """The complete packets this VCDU ends (version 0 only)."""
        return [p for p in self._process(vcdu) if p is not None]

    def _process(self, vcdu):
        if vcdu.vcid != self.vcid or vcdu.version != 1:
            return []
        self.stats['vcdus'] += 1
        if self.last_counter is not None and vcdu.counter != (self.last_counter + 1) % (1 << 24):
            self.stats['gaps'] += 1
            self._drop()
        self.last_counter = vcdu.counter
        zone = vcdu.zone
        if vcdu.pointer == NO_HEADER:
            if self.partial is not None:
                return self._continue(zone, None)
            return []
        if vcdu.pointer >= len(vcdu.zone):
            self.stats['bad_pointer'] += 1
            self._drop()
            return []
        out = []
        if self.partial is not None:
            out += self._continue(zone[:vcdu.pointer], vcdu.pointer)
        return out + self._packets(zone[vcdu.pointer:])

    def _drop(self):
        if self.partial is not None:
            self.stats['dropped'] += 1
        self.partial = None

    def _needed(self, buf):
        """Total bytes of the packet starting buf (header included), or None until its header is complete."""
        return 6 + parse_header(buf[:6])[4] if len(buf) >= 6 else None

    def _continue(self, piece, pointer):
        """Bytes continuing the packet in progress. pointer: where the next header starts (None: not in this VCDU)."""
        self.partial += piece
        need = self._needed(self.partial)
        if pointer is None:
            if need is not None and len(self.partial) >= need:
                if len(self.partial) == need:            # ends exactly at the end of this zone
                    out = [self._emit(self.partial)]
                    self.partial = None
                    return out
                self._drop()                             # longer than the zone allows without a new header
            return []
        # a new header starts at pointer, so the packet in progress must end exactly there
        if need is None or len(self.partial) != need:
            self._drop()
            return []
        out = [self._emit(self.partial)]
        self.partial = None
        return out

    def _packets(self, buf):
        out = []
        while buf:
            need = self._needed(buf)
            if need is None or len(buf) < need:          # continues in the next VCDU
                self.partial = bytes(buf)
                return out
            out.append(self._emit(buf[:need]))
            buf = buf[need:]
        return out

    def _emit(self, raw):
        version, apid, flags, seq, _ = parse_header(raw[:6])
        self.stats['packets'] += 1
        return Packet(apid, flags, seq, bytes(raw[6:])) if version == 0 else None


def packets(vcdus, vcid=5):
    """Every valid, non-idle packet of one virtual channel from a list of VCDUs."""
    d = Demux(vcid)
    out = []
    for v in vcdus:
        out += [p for p in d.process(v) if p.apid != IDLE_APID]
    return out
