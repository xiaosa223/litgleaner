import struct

from litgleaner.adapters.images.raster import MAX_PIXELS, decode_png
from litgleaner.ports.images import GeneratedImage


def _indexed(rgb: bytes) -> bytes:
    return bytes(
        (rgb[index] & 224) | ((rgb[index + 1] & 224) >> 3) | (rgb[index + 2] >> 6)
        for index in range(0, len(rgb), 3)
    )


def _lzw(indices: bytes) -> bytes:
    codes: list[int] = []
    for start in range(0, len(indices), 120):
        codes.extend((256, *indices[start : start + 120]))
    codes.append(257)
    output = bytearray()
    buffer, bits = 0, 0
    for code in codes:
        buffer |= code << bits
        bits += 9
        while bits >= 8:
            output.append(buffer & 255)
            buffer >>= 8
            bits -= 8
    if bits:
        output.append(buffer & 255)
    return bytes(output)


def encode_rgb_frames(
    width: int, height: int, frames: tuple[bytes, ...], *, delay: int = 100
) -> bytes:
    if not frames or len(frames) > 6 or not 0 < width * height <= MAX_PIXELS:
        raise ValueError("GIF 尺寸或帧数无效")
    palette = bytes(
        channel
        for index in range(256)
        for channel in (
            ((index >> 5) & 7) * 255 // 7,
            ((index >> 2) & 7) * 255 // 7,
            (index & 3) * 255 // 3,
        )
    )
    output = bytearray(b"GIF89a" + struct.pack("<HHBBB", width, height, 247, 0, 0) + palette)
    output.extend(b"!\xff\x0bNETSCAPE2.0\x03\x01\0\0\0")
    for frame in frames:
        pixels = frame
        if len(frame) == width * height * 4:
            pixels = bytes(channel for index, channel in enumerate(frame) if index % 4 != 3)
        if len(pixels) != width * height * 3:
            raise ValueError("RGB/RGBA 帧长度无效")
        output.extend(b"!\xf9\x04\x04" + struct.pack("<H", delay) + b"\0\0")
        output.extend(b"," + struct.pack("<HHHHB", 0, 0, width, height, 0) + b"\x08")
        encoded = _lzw(_indexed(pixels))
        for start in range(0, len(encoded), 255):
            chunk = encoded[start : start + 255]
            output.extend(bytes((len(chunk),)) + chunk)
        output.append(0)
    return bytes(output) + b";"


class Gif89aEncoder:
    def encode(self, frames: tuple[GeneratedImage, ...]) -> bytes:
        decoded = [decode_png(frame.content) for frame in frames]
        if not decoded or any(item[:2] != decoded[0][:2] for item in decoded):
            raise ValueError("动画帧尺寸必须相同")
        return encode_rgb_frames(decoded[0][0], decoded[0][1], tuple(item[2] for item in decoded))
