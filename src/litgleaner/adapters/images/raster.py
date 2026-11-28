import struct
import zlib

MAX_PIXELS = 4_194_304


def _paeth(left: int, up: int, diagonal: int) -> int:
    prediction = left + up - diagonal
    distances = (abs(prediction - left), abs(prediction - up), abs(prediction - diagonal))
    return (left, up, diagonal)[distances.index(min(distances))]


def _unfilter(raw: bytes, width: int, height: int, channels: int) -> bytes:
    stride = width * channels
    if len(raw) != (stride + 1) * height:
        raise ValueError("PNG 数据长度不符")
    output = bytearray()
    previous = bytearray(stride)
    for row_index in range(height):
        start = row_index * (stride + 1)
        mode, row = raw[start], bytearray(raw[start + 1 : start + 1 + stride])
        if mode > 4:
            raise ValueError("PNG 滤波类型无效")
        for position in range(stride):
            left = row[position - channels] if position >= channels else 0
            up = previous[position]
            diagonal = previous[position - channels] if position >= channels else 0
            predictors = (0, left, up, (left + up) // 2, _paeth(left, up, diagonal))
            row[position] = (row[position] + predictors[mode]) & 255
        output.extend(row)
        previous = row
    return bytes(output)


def decode_png(content: bytes) -> tuple[int, int, bytes]:
    if not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("只支持 PNG 图像")
    position, width, height, channels = 8, 0, 0, 0
    compressed = bytearray()
    ended = False
    while position + 12 <= len(content):
        length = struct.unpack(">I", content[position : position + 4])[0]
        kind = content[position + 4 : position + 8]
        data = content[position + 8 : position + 8 + length]
        checksum = content[position + 8 + length : position + 12 + length]
        if len(checksum) != 4 or struct.unpack(">I", checksum)[0] != zlib.crc32(kind + data):
            raise ValueError("PNG 校验失败")
        position += length + 12
        if kind == b"IHDR":
            width, height, depth, color, method, filtering, interlace = struct.unpack(
                ">IIBBBBB", data
            )
            channels = {2: 3, 6: 4}.get(color, 0)
            if (
                not channels
                or depth != 8
                or method
                or filtering
                or interlace
                or width <= 0
                or height <= 0
                or width * height > MAX_PIXELS
            ):
                raise ValueError("只支持有界、8 位非交错 RGB/RGBA PNG")
        elif kind == b"IDAT":
            compressed.extend(data)
        elif kind == b"IEND":
            ended = True
            break
    if not channels or not ended:
        raise ValueError("PNG 缺少图像头")
    expected = (width * channels + 1) * height
    decoder = zlib.decompressobj()
    raw = decoder.decompress(bytes(compressed), expected + 1)
    if not decoder.eof or len(raw) != expected:
        raise ValueError("PNG 数据超限或不完整")
    pixels = _unfilter(raw, width, height, channels)
    if channels == 4:
        pixels = bytes(channel for index, channel in enumerate(pixels) if index % 4 != 3)
    return width, height, pixels


def encode_png(width: int, height: int, pixels: bytes) -> bytes:
    if len(pixels) != width * height * 3 or not 0 < width * height <= MAX_PIXELS:
        raise ValueError("RGB 图像尺寸无效")
    rows = b"".join(
        b"\0" + pixels[start : start + width * 3] for start in range(0, len(pixels), width * 3)
    )
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + b"".join(
        struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        for kind, data in ((b"IHDR", header), (b"IDAT", zlib.compress(rows)), (b"IEND", b""))
    )
