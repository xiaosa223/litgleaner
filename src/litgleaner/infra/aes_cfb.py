"""AES-128 (FIPS 197) with full-block CFB feedback (SP 800-38A)."""

_SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf"
    "d0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb"
    "e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e"
    "e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16"
)


def _double(value: int) -> int:
    return ((value << 1) ^ (0x11B if value & 0x80 else 0)) & 0xFF


def _round_keys(key: bytes) -> tuple[bytes, ...]:
    rounds = [key]
    constant = 1
    for _ in range(10):
        previous = rounds[-1]
        rotated = previous[13:16] + previous[12:13]
        word = bytearray(_SBOX[value] for value in rotated)
        word[0] ^= constant
        expanded = bytearray()
        for start in range(0, 16, 4):
            word = bytearray(a ^ b for a, b in zip(word, previous[start : start + 4], strict=True))
            expanded.extend(word)
        rounds.append(bytes(expanded))
        constant = _double(constant)
    return tuple(rounds)


def _shift_rows(state: bytes) -> bytearray:
    return bytearray(
        _SBOX[state[4 * ((column + row) % 4) + row]] for column in range(4) for row in range(4)
    )


def _mix_columns(state: bytearray) -> None:
    for offset in range(0, 16, 4):
        column = state[offset : offset + 4]
        total = column[0] ^ column[1] ^ column[2] ^ column[3]
        for row, value in enumerate(column):
            state[offset + row] ^= total ^ _double(value ^ column[(row + 1) % 4])


def _encrypt_block(block: bytes, keys: tuple[bytes, ...]) -> bytes:
    state = bytes(a ^ b for a, b in zip(block, keys[0], strict=True))
    for index, key in enumerate(keys[1:], 1):
        shifted = _shift_rows(state)
        if index < 10:
            _mix_columns(shifted)
        state = bytes(a ^ b for a, b in zip(shifted, key, strict=True))
    return state


def encrypt_aes_128_cfb(plaintext: bytes, key: bytes, iv: bytes) -> bytes:
    if len(key) != 16 or len(iv) != 16:
        raise ValueError("AES-128-CFB requires a 16-byte key and IV")
    keys = _round_keys(key)
    output = bytearray()
    feedback = iv
    for offset in range(0, len(plaintext), 16):
        block = plaintext[offset : offset + 16]
        stream = _encrypt_block(feedback, keys)
        feedback = bytes(a ^ b for a, b in zip(block, stream[: len(block)], strict=True))
        output.extend(feedback)
    return bytes(output)
