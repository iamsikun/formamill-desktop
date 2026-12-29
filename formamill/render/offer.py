"""What a customer may change in a shared file, and how their answer and notes come back.

The offer is signed with a key that never leaves this computer. A returned file can only pick from that offer, so an
edited or invented file is refused. No renderer and no Qt here.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import hmac
import json
import math
from pathlib import Path
import secrets

from ..domain import DesignError, encode
from . import SLOTS, boards, slot
from .labels import LABELS
from .palette import SURFACES, TEXTURES
from .surfaces import finish

FORMAT = "formamill-choices"
WOODS, STONES = ("oak", "walnut", "wenge"), ("marble", "black-marble", "oak")
MORE = {"fronts": ("oak-smoked", "walnut-dark"), "body": ("oak-pale",), "counter": ("marble-gold", "marble-green", "terrazzo")}
PAINTS = ("white", "ivory", "sage", "navy", "graphite")
PICTURED = {"oak": "#b98d62", "walnut": "#6f4d38", "wenge": "#3a2a22", "ash": "#d3bd9d", "marble": "#e6e3dc", "black-marble": "#2b2c2f",
            "planks": "#a8825c", "sample": "#a08a70"}
LIMIT = 256 * 1024
MAX_NOTES, NOTE = 20, 300


def swatch(name, colour=None):
    if colour is None and name in PICTURED:
        return PICTURED[name]
    colour = colour or SURFACES[name][0]
    return "#" + "".join(f"{round(255 * (12.92 * c if c < .0031308 else 1.055 * c ** (1 / 2.4) - .055)):02x}" for c in colour[:3])


def made_colour(key):
    from .library import BUILTIN
    from .recipes import face
    return face(BUILTIN[key]["recipe"])


def targets(compiled, recipe, slots, language="zh", library=False):
    """Exact catalogue woods and stones, plus plain paints, for each kind of board the customer may change. ``library`` adds
    materials that a tour can show and one photo cannot."""
    from .library import BUILTIN, words
    rows, lang = boards(compiled), {"en": 0, "zh": 1, "zh-Hant": 2}[language]
    made = (compiled.get("visual") or {}).get("materials", {})
    overrides, result = {f["target"]: f for f in recipe.get("finishes", [])}, []
    for target in SLOTS:
        own = [r for r in rows if slot(r) == target and r["material"] != "REF_GLASS_6"]
        if target not in slots or not own:
            continue
        shown = Counter((s.name, s.color, bool(s.recipe)) for s in (finish(r, compiled.get("visual_materials", {}), overrides, made) for r in own))
        now, colour, custom = shown.most_common(1)[0][0]
        choices = [{"name": LABELS[k][lang], "finish": k, "swap": True, "swatch": swatch(k)}
                   for k in (STONES if target == "counter" else WOODS) if k != now or custom]
        if library:
            choices += [{"name": words(k, BUILTIN[k], language), "finish": k, "swap": True, "order": "", "swatch": made_colour(k)} for k in MORE[target]]
        choices += [{"name": LABELS[k][lang], "finish": k, "paint": swatch(k)} for k in PAINTS if k != now or custom]
        result.append({"id": target, "label": LABELS[target][lang], "choices": choices,
                       "swatch": swatch(now, colour if colour and (now not in TEXTURES or custom) else None)})
    return result


def key(folder):
    """This computer's signing key. It is made on first use and is never written into a shared file."""
    path = Path(folder) / "offers.key"
    try:
        data = path.read_bytes()
        if len(data) == 32:
            return data
    except FileNotFoundError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = secrets.token_bytes(32)
    path.write_bytes(data)
    path.chmod(0o600)
    return data


def _mac(offer, secret):
    return hmac.new(secret, encode({k: v for k, v in offer.items() if k != "seal"}).encode("utf-8"), "sha256").hexdigest()


def _project(project_id):
    return sha256(project_id.encode("utf-8")).hexdigest()[:24]      # the file does not show the project's own ID


def make(binding, rows, secret):
    offer = {"project": _project(binding["project"]), "revision": binding["revision"],
             "surfaces": [[t["id"], [c["finish"] for c in t["choices"]]] for t in rows]}
    return {**offer, "seal": _mac(offer, secret)}


def make_file(digest, rows, secret):
    """An offer for a SketchUp file. Its answer is a list to read, because FormaMill does not change that file."""
    offer = {"project": _project("skp:" + digest), "revision": digest[:16],
             "surfaces": [[t["label"], [c["name"] for c in t["choices"]]] for t in rows]}
    return {**offer, "seal": _mac(offer, secret)}


def words(text, limit=NOTE):
    """Somebody else's words as one plain line."""
    return " ".join("".join(c if c.isprintable() else " " for c in text[:limit * 2]).split())[:limit]


def _notes(value):
    rows = value.get("notes", [])
    if not isinstance(rows, list) or len(rows) > MAX_NOTES:
        raise ValueError("notes")
    result = []
    for row in rows:
        at = row["at"]
        if not isinstance(row["text"], str) or len(at) != 3 or not all(type(v) in (int, float) and math.isfinite(v) and abs(v) < 1000 for v in at):
            raise ValueError("notes")
        if text := words(row["text"]):
            result.append({"at": [round(float(v), 3) for v in at], "text": text})
    return result


def read(data, project_id, secret):
    """What the customer wants, from the bytes of a returned file. Everything in it is untrusted.

    ``commands`` change a FormaMill design. For a SketchUp file read ``picks``: (surface, finish) names."""
    if len(data) > LIMIT:
        raise DesignError("This is not a FormaMill choice file.")
    try:
        value = json.loads(data)
        offer, picks, notes = value["offer"], value["choices"]["finishes"], _notes(value)
        known = (value["format"] == FORMAT and value["version"] == 1 and isinstance(offer, dict) and isinstance(offer["seal"], str)
                 and isinstance(picks, list))
        sealed = known and hmac.compare_digest(offer["seal"].encode("utf-8"), _mac(offer, secret).encode("ascii"))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise DesignError("This is not a FormaMill choice file.") from exc
    if not known:
        raise DesignError("This is not a FormaMill choice file.")
    if not sealed:
        raise DesignError("This file was changed, or the offer was made on another computer. Nothing was applied.")
    if offer["project"] != _project(project_id):
        raise DesignError("This choice belongs to another project.")
    if len(picks) != len(offer["surfaces"]):
        raise DesignError("This file was changed. Nothing was applied.")
    chosen = []
    for (surface, finishes), n in zip(offer["surfaces"], picks):
        if type(n) is not int or not -1 <= n < len(finishes):
            raise DesignError("This file was changed. Nothing was applied.")
        if n >= 0:
            chosen.append((surface, finishes[n]))
    if not chosen and not notes:
        raise DesignError("The customer kept every finish as designed.")
    return {"picks": chosen, "notes": notes, "revision": offer["revision"],
            "commands": [{"action": "SetFinish", "surface": s, "finish": f} for s, f in chosen if s in SLOTS]}
