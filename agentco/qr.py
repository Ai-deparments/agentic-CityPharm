"""QR codes for links shown on the setup page — the bot's address for the owner's phone camera. Standard library only.

Byte mode (the text as UTF-8), error correction level M (a code stays readable with up to 15 % of it dirty or covered),
versions 1–10 (up to 213 bytes; a Telegram link needs at most 45), the mask chosen by the standard's penalty rules
(ISO/IEC 18004). `matrix(text)` gives the modules; `rows(text)` the same as "1"/"0" strings for the setup page, which
draws them itself.
"""

from __future__ import annotations

from typing import Callable, List, Tuple

LEVEL_M = 0                                              # level M in the format bits (L = 1, M = 0, Q = 3, H = 2)
ECC_PER_BLOCK = (0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26)     # level M, versions 1–10 (index 0 unused)
BLOCKS = (0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5)
MAX_VERSION = 10
MASKS: Tuple[Callable[[int, int], bool], ...] = (       # x = column, y = row
    lambda x, y: (x + y) % 2 == 0,
    lambda x, y: y % 2 == 0,
    lambda x, y: x % 3 == 0,
    lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0,
    lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
)


class QRError(ValueError):
    pass


# ------------------------------------------------------------------ Reed–Solomon over GF(2^8)

def _mul(x: int, y: int) -> int:
    """x · y in GF(2^8) with the QR polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11D)."""
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _divisor(degree: int) -> List[int]:
    """The generator polynomial (x − α^0)(x − α^1)…(x − α^(degree−1)), highest coefficient left out."""
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _mul(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _mul(root, 0x02)
    return result


def _remainder(data: List[int], divisor: List[int]) -> List[int]:
    result = [0] * len(divisor)
    for b in data:
        factor = b ^ result.pop(0)
        result.append(0)
        for i, coef in enumerate(divisor):
            result[i] ^= _mul(coef, factor)
    return result


# ------------------------------------------------------------------ the data

def _raw_modules(ver: int) -> int:
    """Modules left for data in a version once its finder, timing, alignment, format and version patterns are drawn."""
    result = (16 * ver + 128) * ver + 64
    if ver >= 2:
        n = ver // 7 + 2
        result -= (25 * n - 10) * n - 55
        if ver >= 7:
            result -= 36
    return result


def _data_codewords(ver: int) -> int:
    return _raw_modules(ver) // 8 - ECC_PER_BLOCK[ver] * BLOCKS[ver]


def _encode(data: bytes) -> Tuple[int, List[int]]:
    """(the smallest version that holds `data`, its data codewords: mode, count, bytes, terminator, padding)."""
    for ver in range(1, MAX_VERSION + 1):
        count_bits = 8 if ver < 10 else 16
        capacity = _data_codewords(ver) * 8
        if 4 + count_bits + len(data) * 8 <= capacity:
            break
    else:
        raise QRError(f"too long for a QR code here: {len(data)} bytes")
    bits: List[int] = []

    def put(value: int, n: int) -> None:
        bits.extend((value >> i) & 1 for i in range(n - 1, -1, -1))

    put(0b0100, 4)                                       # byte mode
    put(len(data), count_bits)
    for b in data:
        put(b, 8)
    put(0, min(4, capacity - len(bits)))                 # terminator
    put(0, -len(bits) % 8)
    codewords = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(codewords) < capacity // 8:
        codewords.append(pad)
        pad ^= 0xEC ^ 0x11                               # 0xEC, 0x11, 0xEC, …
    return ver, codewords


def _with_ecc(ver: int, data: List[int]) -> List[int]:
    """The data split into blocks, each with its error-correction codewords, interleaved as the standard places them."""
    count, ecc_len = BLOCKS[ver], ECC_PER_BLOCK[ver]
    raw = _raw_modules(ver) // 8
    short_count, short_len = count - raw % count, raw // count
    divisor = _divisor(ecc_len)
    blocks, k = [], 0
    for i in range(count):
        n = short_len - ecc_len + (0 if i < short_count else 1)
        block = data[k:k + n]
        k += n
        ecc = _remainder(block, divisor)
        blocks.append(block + ([0] if i < short_count else []) + ecc)   # the 0 lines short blocks up; never placed
    out = []
    for i in range(len(blocks[0])):
        for j, block in enumerate(blocks):
            if i != short_len - ecc_len or j >= short_count:
                out.append(block[i])
    return out


# ------------------------------------------------------------------ the symbol

class _Symbol:
    def __init__(self, ver: int):
        self.ver, self.size = ver, ver * 4 + 17
        self.dark = [[False] * self.size for _ in range(self.size)]
        self.fixed = [[False] * self.size for _ in range(self.size)]   # function patterns: never data, never masked

    def put(self, x: int, y: int, dark: bool) -> None:
        self.dark[y][x], self.fixed[y][x] = dark, True

    def alignment_positions(self) -> List[int]:
        if self.ver == 1:
            return []
        n = self.ver // 7 + 2
        step = (self.ver * 8 + n * 3 + 5) // (n * 4 - 4) * 2
        return [6] + [self.size - 7 - i * step for i in range(n - 2, -1, -1)]

    def function_patterns(self) -> None:
        size = self.size
        for i in range(size):                            # timing
            self.put(6, i, i % 2 == 0)
            self.put(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):          # finders, with their light separators
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < size and 0 <= y < size:
                        self.put(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        pos = self.alignment_positions()
        last = len(pos) - 1
        for i, ax in enumerate(pos):
            for j, ay in enumerate(pos):
                if (i, j) in ((0, 0), (0, last), (last, 0)):           # where the finders are
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.put(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)
        self.format_bits(0)                              # reserved now, written again with the chosen mask
        self.version_bits()

    def format_bits(self, mask: int) -> None:
        data = LEVEL_M << 3 | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = (data << 10 | rem) ^ 0x5412

        def bit(i: int) -> bool:
            return ((bits >> i) & 1) != 0

        size = self.size
        for i in range(6):
            self.put(8, i, bit(i))
        self.put(8, 7, bit(6))
        self.put(8, 8, bit(7))
        self.put(7, 8, bit(8))
        for i in range(9, 15):
            self.put(14 - i, 8, bit(i))
        for i in range(8):
            self.put(size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.put(8, size - 15 + i, bit(i))
        self.put(8, size - 8, True)                      # the dark module

    def version_bits(self) -> None:
        if self.ver < 7:
            return
        rem = self.ver
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        bits = self.ver << 12 | rem
        for i in range(18):
            dark = ((bits >> i) & 1) != 0
            a, b = self.size - 11 + i % 3, i // 3
            self.put(a, b, dark)
            self.put(b, a, dark)

    def place(self, codewords: List[int]) -> None:
        """Codeword bits in the standard's zigzag: two columns at a time, from the bottom right, up then down."""
        i, total, size = 0, len(codewords) * 8, self.size
        right = size - 1
        while right >= 1:
            if right == 6:                               # the vertical timing pattern
                right = 5
            upward = ((right + 1) & 2) == 0
            for vert in range(size):
                y = size - 1 - vert if upward else vert
                for x in (right, right - 1):
                    if not self.fixed[y][x] and i < total:
                        self.dark[y][x] = ((codewords[i >> 3] >> (7 - (i & 7))) & 1) != 0
                        i += 1
            right -= 2

    def apply_mask(self, mask: int) -> None:
        flip = MASKS[mask]
        for y in range(self.size):
            for x in range(self.size):
                if not self.fixed[y][x] and flip(x, y):
                    self.dark[y][x] = not self.dark[y][x]

    def penalty(self) -> int:
        """The standard's score for how hard a mask makes the code to read: long runs, 2×2 blocks, finder look-alikes,
        and an unbalanced share of dark modules."""
        size, dark = self.size, self.dark
        score = 0
        finder = [True, False, True, True, True, False, True, False, False, False, False]
        lines = [list(row) for row in dark] + [[dark[y][x] for y in range(size)] for x in range(size)]
        for line in lines:
            run = 1
            for a, b in zip(line, line[1:]):
                if a == b:
                    run += 1
                else:
                    score += run - 2 if run >= 5 else 0
                    run = 1
            score += run - 2 if run >= 5 else 0
            for i in range(size - 10):
                if line[i:i + 11] in (finder, finder[::-1]):
                    score += 40
        for y in range(size - 1):
            for x in range(size - 1):
                if dark[y][x] == dark[y][x + 1] == dark[y + 1][x] == dark[y + 1][x + 1]:
                    score += 3
        total = size * size
        darks = sum(sum(row) for row in dark)
        return score + ((abs(darks * 20 - total * 10) + total - 1) // total - 1) * 10


# ------------------------------------------------------------------ what callers use

def matrix(text: str) -> List[List[bool]]:
    """The QR code of `text`: rows of modules, True = dark, without the quiet zone."""
    ver, data = _encode(text.encode("utf-8"))
    codewords = _with_ecc(ver, data)
    best: Tuple[int, List[List[bool]]] = (-1, [])
    for mask in range(8):
        s = _Symbol(ver)
        s.function_patterns()
        s.place(codewords)
        s.apply_mask(mask)
        s.format_bits(mask)
        score = s.penalty()
        if best[0] < 0 or score < best[0]:
            best = (score, s.dark)
    return best[1]


def rows(text: str) -> List[str]:
    """The same modules as text rows of "1" (dark) and "0", as the setup page draws them."""
    return ["".join("1" if dark else "0" for dark in row) for row in matrix(text)]
