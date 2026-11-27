"""Minimal RFC 6455 text transport for Chromium's loopback debugger."""

import base64
import hashlib
import os
import socket
import struct
import time
from typing import Self

MAX_MESSAGE = 120_000_000
_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class CdpProtocolError(OSError):
    pass


class LoopbackWebSocket:
    def __init__(self, sock: socket.socket) -> None:
        self._socket = sock
        self._buffer = bytearray()
        self._fragments = bytearray()
        self._fragmenting = False

    @classmethod
    def connect(cls, port: int, endpoint: str, *, timeout: float = 5.0) -> Self:
        sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        connection = cls(sock)
        try:
            connection._upgrade(port, endpoint, timeout)
        except BaseException:
            connection.close()
            raise
        return connection

    def _upgrade(self, port: int, endpoint: str, timeout: float) -> None:
        key = base64.b64encode(os.urandom(16))
        host = f"127.0.0.1:{port}"
        self._socket.sendall(
            f"GET {endpoint} HTTP/1.1\r\nHost: {host}\r\n".encode()
            + b"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
            + b"Sec-WebSocket-Key: "
            + key
            + b"\r\n\r\n"
        )
        deadline = time.monotonic() + timeout
        while (offset := self._buffer.find(b"\r\n\r\n")) < 0:
            if len(self._buffer) > 16_384:
                raise CdpProtocolError("Debugger handshake exceeds header limit")
            self._read(deadline)
        lines = bytes(self._buffer[:offset]).split(b"\r\n")
        del self._buffer[: offset + 4]
        headers = {
            key.lower(): value.strip()
            for key, _, value in (line.partition(b":") for line in lines[1:])
        }
        expected = base64.b64encode(hashlib.sha1(key + _GUID, usedforsecurity=False).digest())
        connection_tokens = headers.get(b"connection", b"").lower().split(b",")
        if (
            lines[0].split()[1:2] != [b"101"]
            or headers.get(b"sec-websocket-accept") != expected
            or headers.get(b"upgrade", b"").lower() != b"websocket"
            or b"upgrade" not in {token.strip() for token in connection_tokens}
        ):
            raise CdpProtocolError("Invalid debugger WebSocket handshake")

    def _read(self, deadline: float) -> None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Debugger read timed out")
        self._socket.settimeout(remaining)
        chunk = self._socket.recv(65_536)
        if not chunk:
            raise CdpProtocolError("Debugger connection closed")
        self._buffer.extend(chunk)

    def _send(self, opcode: int, data: bytes) -> None:
        size = len(data)
        header = bytes([0x80 | opcode])
        if size < 126:
            header += bytes([0x80 | size])
        elif size <= 0xFFFF:
            header += struct.pack("!BH", 0xFE, size)
        else:
            header += struct.pack("!BQ", 0xFF, size)
        mask = os.urandom(4)
        masked = bytes(value ^ mask[index % 4] for index, value in enumerate(data))
        self._socket.settimeout(5)
        self._socket.sendall(header + mask + masked)

    def send_text(self, text: str) -> None:
        self._send(1, text.encode())

    def _frame(self, deadline: float) -> tuple[bool, int, bytes]:
        while len(self._buffer) < 2:
            self._read(deadline)
        flags, size = self._buffer[:2]
        if flags & 0x70 or size & 0x80:
            raise CdpProtocolError("Invalid server frame flags")
        offset = 2
        if size in (126, 127):
            offset += 2 if size == 126 else 8
            while len(self._buffer) < offset:
                self._read(deadline)
            size = int.from_bytes(self._buffer[2:offset], "big")
        final = bool(flags & 0x80)
        opcode = flags & 0x0F
        if size > MAX_MESSAGE or (opcode >= 8 and (size > 125 or not final)):
            raise CdpProtocolError("Invalid debugger frame size")
        while len(self._buffer) < offset + size:
            self._read(deadline)
        data = bytes(self._buffer[offset : offset + size])
        del self._buffer[: offset + size]
        return final, opcode, data

    def receive_text(self, deadline: float) -> str:
        while True:
            final, opcode, data = self._frame(deadline)
            if opcode == 8:
                self._send(8, data)
                raise CdpProtocolError("Debugger ended the WebSocket session")
            if opcode == 9:
                self._send(10, data)
                continue
            if opcode == 10:
                continue
            if opcode != (0 if self._fragmenting else 1):
                raise CdpProtocolError("Unexpected debugger frame opcode")
            self._fragments.extend(data)
            if len(self._fragments) > MAX_MESSAGE:
                raise CdpProtocolError("Debugger message exceeds size limit")
            self._fragmenting = not final
            if final:
                text = self._fragments.decode()
                self._fragments.clear()
                return text

    def close(self) -> None:
        self._socket.close()
