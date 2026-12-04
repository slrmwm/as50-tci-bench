"""Baxter Auto Syringe AS50 RS-232 driver (bench/research prototype).

Source: Auto Syringe AS50 Infusion Pump Programmer's Manual, AS3AB3008 Rev.0
  p.6  9600 baud, 8N1, no hardware/software handshake; pump replies only to host,
       within 3 s (typically 0.2 s); host sends next message only after a reply/timeout
  p.7  message = [BODY] + 2-byte CRC (CCITT poly 0x1021, init 0, MSB first, brackets included)
  p.8  replies: [ACK] / [RESEND] / [REJECTnn] / [SUBJECT=data]
  p.9  numeric data: no leading zeros, field width limits (PRIRATE 3 digits, DOSE/CONC/WT 4 ...)
  p.18 3 overruns in a row -> COMM FAULT, pump drops out of Computer Control mode
  p.19 failsafe -> pump stops talking; retry >=3 times before declaring it unresponsive
  p.30 SILENCE (Computer Control only): mutes the current alert/alarm tone for 2 min; the
       2 min restart with each SILENCE; an alarm that starts during the silence sounds again
  App. A CRC pseudo-code; App. B STATUS bits (IDLE 1:1 = Standby >2 min, reset only by a keypress)

NOT validated for clinical use. The manual (p.1-2) makes the institution responsible for
validating any remote-control software. Use on a bench with water until validated.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

try:
    import serial  # pyserial
except ImportError:  # allow CRC/format tests without pyserial
    serial = None


# ---------------------------------------------------------------- framing / CRC
def crc16(data: bytes) -> int:
    """CRC-16/XMODEM (poly 0x1021, init 0x0000, no reflection) = Appendix A."""
    acc = 0
    for b in data:
        acc ^= b << 8
        for _ in range(8):
            acc = ((acc << 1) ^ 0x1021) & 0xFFFF if acc & 0x8000 else (acc << 1) & 0xFFFF
    return acc


def frame(body: str) -> bytes:
    """'[DEV?]' -> b'[DEV?]' + CRC (high byte first)."""
    raw = body.encode("ascii")
    c = crc16(raw)
    return raw + bytes([c >> 8, c & 0xFF])


def fmt_rate(ml_h: float, strip_leading_zero: bool = True) -> str:
    """Format a rate for PRIRATE: max 3 digit positions (decimal point not counted).

    Leading zeros must be omitted (p.9). Whether '0.5' must be sent as '.5' is not
    explicit in the manual -> keep strip_leading_zero configurable and test on the pump.
    """
    if ml_h < 0:
        raise ValueError("negative rate")
    if ml_h >= 100:
        s = str(int(round(ml_h)))
    elif ml_h >= 10:
        s = f"{ml_h:.1f}"
    else:
        s = f"{ml_h:.2f}"
    if strip_leading_zero and s.startswith("0."):
        s = s[1:]
    return s


# ---------------------------------------------------------------- STATUS bits (App. B)
# digit index 1..8 left->right, bit 3..0 within each hex digit
STATUS_BITS = {
    (1, 3): "DUE", (1, 2): "COMPLETE", (1, 1): "IDLE", (1, 0): "LOW",
    (2, 3): "NEARVOL", (2, 2): "MOUNT", (2, 1): "BLOCKED", (2, 0): "VOLUME",
    (3, 3): "BATTERY", (3, 2): "EMPTY", (3, 1): "BATTLOW", (3, 0): "EDIT",
    (4, 3): "STRTBOLUS", (4, 2): "RUNNING", (4, 1): "WAITING", (4, 0): "COMMFAIL",
    (5, 3): "BOLUSCOMP", (5, 1): "TOTALCLR", (5, 0): "CHANGE",
    (6, 3): "PURGE", (6, 2): "COMMTIMEOUT", (6, 1): "REMOTE", (6, 0): "VOLINC",
    (7, 3): "PLUNGER", (7, 2): "FLANGE", (7, 1): "BARREL", (7, 0): "BATTFAIL",
    # digit 8: definitions not captured in our copy -> reported raw
}
ALARM_FLAGS = ("BLOCKED", "EMPTY", "MOUNT", "COMMTIMEOUT", "COMMFAIL", "BATTFAIL")
# Every status bit whose condition sounds a tone, except IDLE (PUMP IS IDLE). Sources: App. B;
# Operator's Manual 07-19-B3-430 pp.77-81. tci_as50.py sends SILENCE for PUMP IS IDLE only when
# none of these is set, so these tones are never muted by the controller.
TONE_FLAGS = ALARM_FLAGS + ("DUE", "COMPLETE", "LOW", "NEARVOL", "VOLUME", "BATTLOW",
                            "PLUNGER", "FLANGE", "BARREL")


def decode_status(hex8: str) -> set[str]:
    hex8 = hex8.strip()
    if len(hex8) != 8:
        raise ValueError(f"STATUS must be 8 hex digits, got {hex8!r}")
    flags = set()
    for d, ch in enumerate(hex8, start=1):
        v = int(ch, 16)
        for bit in range(4):
            if v & (1 << bit) and (d, bit) in STATUS_BITS:
                flags.add(STATUS_BITS[(d, bit)])
    return flags


# ---------------------------------------------------------------- errors
class AS50Error(Exception):
    pass


class AS50Reject(AS50Error):
    def __init__(self, code: str, body: str):
        super().__init__(f"REJECT{code} for {body}")
        self.code = code


class AS50Timeout(AS50Error):
    pass


# ---------------------------------------------------------------- driver
@dataclass
class Reply:
    body: str          # text inside the brackets
    crc_ok: bool
    raw: bytes


class AS50:
    def __init__(self, port: str, reply_timeout: float = 3.5, retries: int = 3, log=None, min_gap: float = 0.2):
        if serial is None:
            raise RuntimeError("pip install pyserial")
        self.ser = serial.Serial(
            port, baudrate=9600, bytesize=serial.EIGHTBITS, parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE, xonxoff=False, rtscts=False, dsrdtr=False,
            timeout=0.05,
        )
        self.reply_timeout = reply_timeout
        self.retries = retries
        self.log = log or (lambda *a: None)
        # quiet time between the end of one exchange and the next message. The pump answers only
        # after a message (p.6), but bench runs 2026-12-04 ended in fail-safe ERROR M016015, which
        # Service Manual §6.4 p.6-9 lists as "sys task failed to wake up OR serial communication
        # overrun"; back-to-back messages are the suspected trigger (unconfirmed).
        self.min_gap = min_gap
        self._t_last = 0.0

    def close(self):
        self.ser.close()

    # one message in flight at a time (p.6, p.18)
    def _read_reply(self) -> Reply:
        buf = bytearray()
        deadline = time.monotonic() + self.reply_timeout
        while time.monotonic() < deadline:
            buf += self.ser.read(64)
            start = buf.find(b"[")
            if start >= 0:
                end = buf.find(b"]", start)
                if end >= 0 and len(buf) >= end + 3:      # ']' + 2 CRC bytes
                    msg = bytes(buf[start:end + 1])
                    rx_crc = (buf[end + 1] << 8) | buf[end + 2]
                    return Reply(msg[1:-1].decode("ascii", "replace"),
                                 crc16(msg) == rx_crc, bytes(buf[start:end + 3]))
        raise AS50Timeout(f"no complete reply within {self.reply_timeout}s (got {bytes(buf)!r})")

    def transact(self, body: str) -> str:
        last_err = None
        for attempt in range(1, self.retries + 1):
            wait = self.min_gap - (time.monotonic() - self._t_last)
            if wait > 0:
                time.sleep(wait)
            self.ser.reset_input_buffer()
            out = frame(body)
            self.ser.write(out)
            self.log("TX", out)
            try:
                r = self._read_reply()
            except AS50Timeout as e:
                self._t_last = time.monotonic()
                last_err = e
                self.log("TIMEOUT", attempt, str(e))
                continue
            self._t_last = time.monotonic()
            self.log("RX", r.raw, "crc_ok" if r.crc_ok else "CRC BAD")
            if not r.crc_ok or r.body == "RESEND":
                last_err = AS50Error(f"CRC/RESEND on attempt {attempt}")
                continue
            return r.body
        raise last_err or AS50Error("unknown")

    def query(self, subject: str) -> str:
        body = self.transact(f"[{subject}?]")
        if body.startswith("REJECT"):
            raise AS50Reject(body[6:], subject + "?")
        if "=" not in body:
            raise AS50Error(f"unexpected reply {body!r}")
        _, data = body.split("=", 1)
        return data

    def command(self, subject: str, data: str | None = None) -> None:
        body = f"[{subject}]" if data is None else f"[{subject}={data}]"
        reply = self.transact(body)
        if reply == "ACK":
            return
        if reply.startswith("REJECT"):
            raise AS50Reject(reply[6:], body)
        raise AS50Error(f"unexpected reply {reply!r} to {body}")

    # convenience -------------------------------------------------------------
    def status(self) -> set[str]:
        return decode_status(self.query("STATUS"))

    def silence(self) -> None:
        """Mute the current tone for 2 minutes (p.30). Needs Computer Control (else REJECT00)."""
        self.command("SILENCE")

    def set_rate(self, ml_h: float, strip_leading_zero: bool = True) -> str:
        s = fmt_rate(ml_h, strip_leading_zero)
        self.command("PRIRATE", s)
        return s
