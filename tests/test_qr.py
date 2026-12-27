"""Label symbols must equal the ones the QR library makes."""
from random import Random

import pytest
import qrcode

from formamill.qr import _penalty, matrix


def reference(text, level=qrcode.constants.ERROR_CORRECT_M):
    code = qrcode.QRCode(error_correction=level, border=4)
    code.add_data(text)
    rows = ["".join("01"[bool(cell)] for cell in row) for row in code.get_matrix()]
    return code.version, rows


@pytest.mark.parametrize("seed", range(24))
def test_symbols_equal_the_library(seed):
    random = Random(seed)
    alphabet = random.choice(("0123456789", "ABCDEFGHIJ $%*+-./:", "formamill:/板件%20-_0123456789abcdef"))
    for length in (1, random.randint(2, 60), random.randint(60, 260)):
        text = "".join(random.choice(alphabet) for _ in range(length))
        assert matrix(text) == reference(text)[1], text


def test_versions_modes_and_levels():
    seen = set()
    texts = ["a" * length for length in range(1, 900, 53)]
    texts += ["7" * 400, "AB-" * 90, "7" * 21 + "part" + "A" * 30, "板件" * 40, "0", "A", "\0" * 9]
    for text in texts:
        for level in range(4):
            version, rows = reference(text, level)
            seen.add(version)
            assert matrix(text, level) == rows, (text, level)
    assert {1, 7, 10, 27} <= seen or max(seen) >= 27


def test_text_too_long_is_refused():
    with pytest.raises(qrcode.exceptions.DataOverflowError):
        matrix("a" * 3000)


def test_penalty_counts_each_rule():
    from qrcode.util import lost_point
    random = Random(5)
    for n in (21, 33, 45):
        for density in (.1, .5, .9):
            cells = [[random.random() < density for _ in range(n)] for _ in range(n)]
            rows = sum(1 << r * (n + 1) + c for r in range(n) for c in range(n) if cells[r][c])
            columns = sum(1 << c * (n + 1) + r for r in range(n) for c in range(n) if cells[r][c])
            assert _penalty(rows, columns, n) == lost_point(cells)
