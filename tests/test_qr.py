"""QR codes for the setup page (agentco/qr.py). The golden code below was read back exactly by Apple's CoreImage QR
detector, as were codes of every version 1–10 (UTF-8 Cyrillic included) when this module was written."""

from __future__ import annotations

import pytest

from agentco import qr

BOT = [                                     # "https://t.me/acme_ai_bot": version 2, level M
    "1111111011011001001111111",
    "1000001001100110101000001",
    "1011101010010101001011101",
    "1011101001001110001011101",
    "1011101000101110001011101",
    "1000001011110000101000001",
    "1111111010101010101111111",
    "0000000000101010100000000",
    "1010001100111000100100101",
    "0101100011000101101001011",
    "0101111000110111000111101",
    "0110000110110011001101000",
    "0011101101000101101000001",
    "0000110001000111101100011",
    "1101101100010001000001101",
    "0011000010100010010111000",
    "1111001100011001111110010",
    "0000000011001000100010001",
    "1111111010001010101010001",
    "1000001001011001100010000",
    "1011101001101001111110010",
    "1011101001100101110010110",
    "1011101011011000010111011",
    "1000001001001010110110000",
    "1111111011010001101001001",
]


def test_the_bot_link_gives_the_code_a_phone_reads():
    assert qr.rows("https://t.me/acme_ai_bot") == BOT


@pytest.mark.parametrize("size, version", [(14, 1), (15, 2), (26, 2), (42, 3), (45, 4), (62, 4), (84, 5), (106, 6),
                                           (122, 7), (152, 8), (180, 9), (213, 10)])
def test_the_smallest_version_that_holds_the_text(size, version):
    assert len(qr.matrix("x" * size)) == version * 4 + 17


def test_longer_than_version_10_is_refused():
    with pytest.raises(qr.QRError):
        qr.matrix("x" * 214)


def _eval(codewords, x):
    """The block as a polynomial (first codeword = highest power), evaluated at x in GF(2^8)."""
    y = 0
    for c in codewords:
        y = qr._mul(y, x) ^ c
    return y


@pytest.mark.parametrize("text", ["https://t.me/acme_ai_bot", "y" * 80, "e" * 178, "Ташкент — " * 11])
def test_every_block_carries_correct_error_correction(text):
    ver, data = qr._encode(text.encode("utf-8"))
    out = qr._with_ecc(ver, data)
    count, ecc = qr.BLOCKS[ver], qr.ECC_PER_BLOCK[ver]
    raw = qr._raw_modules(ver) // 8
    short_count, short_len = count - raw % count, raw // count
    assert len(out) == raw
    sizes = [short_len - ecc + (0 if i < short_count else 1) for i in range(count)]
    blocks = [[] for _ in range(count)]
    k = 0
    for i in range(max(sizes)):                               # undo the interleaving: data first, then the ecc
        for j in range(count):
            if i < sizes[j]:
                blocks[j].append(out[k])
                k += 1
    for _ in range(ecc):
        for j in range(count):
            blocks[j].append(out[k])
            k += 1
    assert [b[:sizes[j]] for j, b in enumerate(blocks)] == [data[sum(sizes[:j]):sum(sizes[:j + 1])] for j in range(count)]
    root = 1
    for _ in range(ecc):                                      # a valid code word is zero at α^0 … α^(ecc−1)
        assert all(_eval(block, root) == 0 for block in blocks)
        root = qr._mul(root, 2)


def test_the_format_bits_say_level_m_and_the_mask_both_times():
    m = qr.matrix("https://t.me/acme_ai_bot")
    size = len(m)
    first = [m[i][8] for i in range(6)] + [m[7][8], m[8][8], m[8][7]] + [m[8][14 - i] for i in range(9, 15)]
    second = [m[8][size - 1 - i] for i in range(8)] + [m[size - 15 + i][8] for i in range(8, 15)]
    assert first == second
    bits = sum(1 << i for i, b in enumerate(first) if b) ^ 0x5412
    level, mask = bits >> 13, (bits >> 10) & 7
    rem = bits >> 10
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    assert level == qr.LEVEL_M and 0 <= mask < 8 and (bits & 0x3FF) == rem     # its BCH check holds
    assert m[size - 8][8] is True                                                 # the dark module
