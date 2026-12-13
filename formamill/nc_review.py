"""Read a limited NC dialect as data, without running a machine or interpreting macros.

Only metric absolute linear moves. Coordinates in the trace are integer micrometres.
Missing initial axes remain unknown. An initial G90 assumption requires explicit consent.
"""
import argparse
from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path
import re

WORD = re.compile(r"([A-Z])([+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+))")
COMMENT = re.compile(r"\([^()]*\)")


@dataclass(frozen=True)
class Move:
    line: int
    mode: int
    xyz: tuple
    inherited: bool


def parse(text, *, assume_absolute=False):
    if len(text) > 8_000_000:
        raise ValueError("NC input exceeds review size limit")
    metric = ended = False
    absolute = assume_absolute
    mode = None
    position = [None]*3
    moves = []
    for n, raw in enumerate(text.splitlines(), 1):
        def fail(reason):
            raise ValueError(f"Line {n}: {reason}")

        if n > 200000 or len(raw) > 2048:
            fail("input exceeds review limits")
        line = COMMENT.sub(" ", raw).split(";", 1)[0].strip().upper()
        if not line or line == "%":
            continue
        if ended:
            fail("unexpected data after program end")
        values, codes, cursor = {}, set(), 0
        for match in WORD.finditer(line):
            if line[cursor:match.start()].strip():
                fail("unrecognized NC syntax")
            cursor = match.end()
            k, v = match[1], match[2]
            if len(v) > 18:
                fail("number too long")
            value = Decimal(v)
            if k == "G":
                if value not in (0, 1, 17, 21, 90, 94) or value in codes:
                    fail(f"unsupported or repeated G{v}")
                codes.add(int(value))
            elif k in "XYZFTMSN" and k not in values:
                values[k] = value
            else:
                fail(f"unsupported or repeated {k}")
        if line[cursor:].strip() or not cursor:
            fail("unrecognized NC syntax")
        if 0 in codes and 1 in codes:
            fail("conflicting motion modes")
        metric |= 21 in codes
        absolute |= 90 in codes
        explicit = codes & {0, 1}
        if explicit:
            mode = next(iter(explicit))
        m = values.get("M")
        if m is not None and m not in (2, 3, 5, 6, 30):
            fail("unsupported M code")
        ended = m in (2, 30)
        if values.keys() & set("XYZ"):
            if ended or m == 6 or not metric or not absolute or mode is None:
                fail("motion needs G21, absolute mode and an unambiguous G0/G1")
            for i, axis in enumerate("XYZ"):
                if axis in values:
                    um = values[axis] * 1000
                    if abs(um) > 1_000_000_000 or um != um.to_integral_value():
                        fail("coordinate out of range or finer than one micrometre")
                    position[i] = int(um)
            moves.append(Move(n, mode, tuple(position), not explicit))
    if not moves:
        raise ValueError("No linear motions found")
    return moves


def summary(moves):
    limits = []
    for i in range(3):
        axis = [m.xyz[i] for m in moves if m.xyz[i] is not None]
        limits.append([min(axis)/1000, max(axis)/1000] if axis else None)
    return {"moves": len(moves), "inherited_motion": sum(m.inherited for m in moves),
            "rapid": sum(m.mode == 0 for m in moves), "feed": sum(m.mode == 1 for m in moves),
            "partial_positions": sum(None in m.xyz for m in moves), "xyz_bounds_mm": limits,
            "machine_ready": False}


def read(path, *, assume_absolute=False):
    with Path(path).open("rb") as f:
        raw = f.read(8_000_001)
    if len(raw) > 8_000_000:
        raise ValueError("NC input exceeds 8 MB")
    return parse(raw.decode("utf-8-sig"), assume_absolute=assume_absolute)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--assume-absolute", action="store_true")
    args = parser.parse_args()
    print(json.dumps(summary(read(args.path, assume_absolute=args.assume_absolute)), indent=2))
