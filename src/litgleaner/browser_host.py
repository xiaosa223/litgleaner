"""Native Messaging discovery over length-prefixed JSON on stdio."""

import argparse
import json
import struct
import sys
from pathlib import Path
from typing import BinaryIO

_LENGTH = struct.Struct("<I")
_MAX_MESSAGE = 64 * 1024


def _discover(path: Path, message: object) -> dict[str, object]:
    if not isinstance(message, dict) or message.get("type") != "discover":
        return {"ok": False, "error": "unsupported_message"}
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        url, token, instance_id = (state[key] for key in ("base_url", "token", "instance_id"))
        if all(isinstance(value, str) and value for value in (url, token, instance_id)):
            return {"ok": True, "url": url, "token": token, "instance_id": instance_id}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"ok": False, "error": "bridge_unavailable"}


def serve(bridge_file: Path, source: BinaryIO, sink: BinaryIO) -> None:
    while header := source.read(_LENGTH.size):
        if len(header) != _LENGTH.size:
            return
        (size,) = _LENGTH.unpack(header)
        if size > _MAX_MESSAGE:
            return
        payload = source.read(size)
        if len(payload) != size:
            return
        try:
            response = _discover(bridge_file, json.loads(payload))
        except ValueError:
            response = {"ok": False, "error": "invalid_message"}
        encoded = json.dumps(response).encode()
        sink.write(_LENGTH.pack(len(encoded)) + encoded)
        sink.flush()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bridge-file", required=True, type=Path)
    args, _ = parser.parse_known_args()
    serve(args.bridge_file, sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    main()
