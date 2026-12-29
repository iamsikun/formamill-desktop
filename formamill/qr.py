"""QR symbols for board labels.

``qrcode`` decides how text is split into chunks and where every module goes. It then works module by module in Python,
which was most of the time of a large export. Here a symbol is one integer with a row of modules every ``n + 1`` bits,
so masks, penalties and error correction are a few integer operations. The symbols are the same ones ``qrcode`` makes.
"""
from functools import lru_cache
from itertools import chain, zip_longest
from operator import itemgetter

from .libraries import ensure

ensure()                                                # the app's own process has these libraries only on demand

import qrcode
from qrcode import base, util

FINDER = (0b00001011101, 0b10111010000)        # 1:1:3:1:1 with four light modules on one side


def _pack(cells, n):
    """An integer whose bit ``row * (n + 1) + column`` is that module."""
    return sum(1 << row * (n + 1) + column for row, column in cells)


@lru_cache(maxsize=8)
def _layout(version, level):
    """What all symbols of one version share: fixed modules, the order of data modules and the masks."""
    n = version * 4 + 17

    def place(test, mask):
        code = qrcode.QRCode(version=version, error_correction=level, mask_pattern=0)
        code.data_cache, code.map_data = [], lambda data, pattern: None
        code.makeImpl(test, mask)
        return code

    def both(cells):
        return _pack(cells, n), _pack([(c, r) for r, c in cells], n)

    def dark(code):
        return [(r, c) for r, row in enumerate(code.modules) for c, cell in enumerate(row) if cell]

    code, positions = place(True, 0), []

    class Recorder(list):
        def __setitem__(self, column, value):
            positions.append((self.row, column))
            super().__setitem__(column, value)

    blank = both(dark(code))
    for r, row in enumerate(code.modules):
        code.modules[r] = Recorder(row)
        code.modules[r].row = r
    del code.map_data
    code.map_data([], 0)
    masks = [both([(r, c) for r, c in positions if inverted(r, c)]) for inverted in map(util.mask_func, range(8))]
    # Bit strings are most significant first, so gather the data bits from the highest module down.
    orders = []
    for key in (lambda rc: rc, lambda rc: rc[::-1]):
        at = {key(rc)[0] * (n + 1) + key(rc)[1]: i for i, rc in enumerate(positions)}
        orders.append(itemgetter(*(at.get(bit, len(positions)) for bit in reversed(range(n * (n + 1))))))
    finished = [_pack(dark(place(False, mask)), n) for mask in range(8)]
    return n, len(positions), blank, orders, masks, finished


@lru_cache(maxsize=8)
def _windows(n):
    """For each width, the starts of that many consecutive modules within a row."""
    every = _pack([(r, 0) for r in range(n)], n)
    return {width: every * ((1 << n - width + 1) - 1) for width in (1, 2, 11)}


def _penalty(rows, columns, n):
    starts, points = _windows(n), 0
    for lines in (rows, columns):
        light = ~lines
        same = ~(lines ^ lines >> 1) & starts[2]
        fives = same & same >> 1
        fives &= fives >> 2                                    # starts of five equal modules
        points += fives.bit_count() + 2 * (fives & ~(fives << 1)).bit_count()
        for finder in FINDER:
            found = starts[11]
            for k in range(11):
                found &= (lines if finder >> k & 1 else light) >> k
            points += 40 * found.bit_count()
    same = ~(rows ^ rows >> 1) & starts[2]
    points += 3 * (same & same >> n + 1 & ~(rows ^ rows >> n + 1)).bit_count()
    return points + 10 * int(abs(float(rows.bit_count()) / n ** 2 * 100 - 50) / 5)


@lru_cache(maxsize=None)
def _remainders(count):
    """The generator polynomial of ``count`` error correction bytes times each byte value."""
    poly = base.Polynomial([1], 0)
    for i in range(count):
        poly = poly * base.Polynomial([1, base.gexp(i)], 0)
    logs = [base.glog(value) for value in list(poly)[1:]]
    return [0] + [int.from_bytes(bytes(base.gexp(log + base.glog(k)) for log in logs), "big") for k in range(1, 256)]


def _correction(data, count):
    table, top, rest = _remainders(count), 8 * (count - 1), 0
    keep = (1 << top) - 1
    for byte in data:
        rest = (rest & keep) << 8 ^ table[rest >> top ^ byte]
    return rest.to_bytes(count, "big")


def _bits(chunk):
    """The payload of one chunk as a string of 0 and 1."""
    data = chunk.data
    if chunk.mode == util.MODE_NUMBER:
        groups = [data[i:i + 3] for i in range(0, len(data), 3)]
        return "".join(f"{int(group):0{util.NUMBER_LENGTH[len(group)]}b}" for group in groups)
    if chunk.mode == util.MODE_ALPHA_NUM:
        values = [util.ALPHA_NUM.index(byte) for byte in data]
        pairs = [f"{a * 45 + b:011b}" for a, b in zip(values[::2], values[1::2])]
        return "".join(pairs) + (f"{values[-1]:06b}" if len(values) % 2 else "")
    return f"{int.from_bytes(data, 'big'):0{8 * len(data)}b}"


def _fit(chunks, level):
    """The smallest version that holds the chunks, and their bits."""
    payloads, version = [_bits(chunk) for chunk in chunks], 1
    while True:
        sizes = util.mode_sizes_for_version(version)
        bits = "".join(f"{chunk.mode:04b}{len(chunk):0{sizes[chunk.mode]}b}{payload}"
                       for chunk, payload in zip(chunks, payloads))
        limits = util.BIT_LIMIT_TABLE[level]
        version = next((v for v in range(version, 41) if len(bits) <= limits[v]), None)
        if version is None:
            raise qrcode.exceptions.DataOverflowError()
        if util.mode_sizes_for_version(version) is sizes:
            return version, bits


def _codewords(version, level, bits):
    """Padded data and error correction bytes, interleaved between blocks."""
    blocks = base.rs_blocks(version, level)
    size = sum(block.data_count for block in blocks)
    bits += "0" * min(size * 8 - len(bits), 4)
    data = int(bits.ljust(-(-len(bits) // 8) * 8, "0"), 2).to_bytes(-(-len(bits) // 8), "big")
    data += bytes((util.PAD0, util.PAD1)) * size
    parts, start = [], 0
    for block in blocks:
        parts.append(data[start:start + block.data_count])
        start += block.data_count
    checks = [_correction(part, block.total_count - block.data_count) for part, block in zip(parts, blocks)]
    return bytes(byte for group in chain(zip_longest(*parts), zip(*checks)) for byte in group if byte is not None)


def matrix(text, level=qrcode.constants.ERROR_CORRECT_M):
    """Rows of the symbol from the top as strings of 0 and 1, with the quiet zone of four light modules."""
    version, bits = _fit(list(util.optimal_data_chunks(text, minimum=20)), level)
    n, count, blank, orders, masks, finished = _layout(version, level)
    codewords = _codewords(version, level, bits)
    bits = f"{int.from_bytes(codewords, 'big'):0{8 * len(codewords)}b}"[:count].ljust(count + 1, "0")
    rows, columns = (int("".join(order(bits)), 2) for order in orders)
    scores = [_penalty((rows | blank[0]) ^ a, (columns | blank[1]) ^ b, n) for a, b in masks]
    mask = scores.index(min(scores))
    symbol = f"{rows ^ masks[mask][0] | finished[mask]:0{n * (n + 1)}b}"[::-1]
    edge = ["0" * (n + 8)] * 4
    return edge + [f"0000{symbol[start:start + n]}0000" for start in range(0, n * (n + 1), n + 1)] + edge
