"""What a customer may change in a shared photo, and how their answer comes back as ordinary commands.

The offer is signed with a key that never leaves this computer. A returned file can only pick from that offer, so an
edited or invented file is refused. No renderer and no Qt here.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import hmac
import json
from pathlib import Path
import secrets

from ..domain import DesignError, encode
from . import SLOTS, boards, slot
from .labels import LABELS
from .palette import SURFACES, TEXTURES
from .surfaces import finish

FORMAT = "formamill-choices"
WOODS, STONES = ("oak", "walnut", "wenge"), ("marble", "black-marble", "oak")
PAINTS = ("white", "ivory", "sage", "navy", "graphite")
PICTURED = {"oak": "#b98d62", "walnut": "#6f4d38", "wenge": "#3a2a22", "ash": "#d3bd9d", "marble": "#e6e3dc", "black-marble": "#2b2c2f",
            "planks": "#a8825c", "sample": "#a08a70"}
LIMIT = 256 * 1024


def swatch(name, colour=None):
    if colour is None and name in PICTURED:
        return PICTURED[name]
    colour = colour or SURFACES[name][0]
    return "#" + "".join(f"{round(255 * (12.92 * c if c < .0031308 else 1.055 * c ** (1 / 2.4) - .055)):02x}" for c in colour[:3])


def targets(compiled, recipe, slots, language="zh"):
    """Exact catalogue woods and stones, plus plain paints, for each kind of board the customer may change."""
    rows, lang = boards(compiled), {"en": 0, "zh": 1, "zh-Hant": 2}[language]
    overrides, result = {f["target"]: f for f in recipe.get("finishes", [])}, []
    for target in SLOTS:
        own = [r for r in rows if slot(r) == target and r["material"] != "REF_GLASS_6"]
        if target not in slots or not own:
            continue
        shown = Counter((s.name, s.color) for s in (finish(r, compiled.get("visual_materials", {}), overrides) for r in own))
        now, colour = shown.most_common(1)[0][0]
        choices = [{"name": LABELS[k][lang], "finish": k, "swap": True, "swatch": swatch(k)}
                   for k in (STONES if target == "counter" else WOODS) if k != now]
        choices += [{"name": LABELS[k][lang], "finish": k, "paint": swatch(k)} for k in PAINTS if k != now]
        result.append({"id": target, "label": LABELS[target][lang], "choices": choices,
                       "swatch": swatch(now, None if now in TEXTURES else colour)})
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


def read(data, project_id, secret):
    """(commands, revision the customer saw) from the bytes of a returned file. Everything in it is untrusted."""
    if len(data) > LIMIT:
        raise DesignError("This is not a FormaMill choice file.")
    try:
        value = json.loads(data)
        offer, picks = value["offer"], value["choices"]["finishes"]
        known = (value["format"] == FORMAT and value["version"] == 1 and isinstance(offer, dict) and isinstance(offer["seal"], str)
                 and isinstance(picks, list))
        sealed = known and hmac.compare_digest(offer["seal"].encode("utf-8"), _mac(offer, secret).encode("ascii"))
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise DesignError("This is not a FormaMill choice file.") from exc
    if not known:
        raise DesignError("This is not a FormaMill choice file.")
    if not sealed:
        raise DesignError("This file was changed, or the offer was made on another computer. Nothing was applied.")
    if offer["project"] != _project(project_id):
        raise DesignError("This choice belongs to another project.")
    if len(picks) != len(offer["surfaces"]):
        raise DesignError("This file was changed. Nothing was applied.")
    commands = []
    for (surface, finishes), n in zip(offer["surfaces"], picks):
        if type(n) is not int or not -1 <= n < len(finishes):
            raise DesignError("This file was changed. Nothing was applied.")
        if n >= 0:
            commands.append({"action": "SetFinish", "surface": surface, "finish": finishes[n]})
    if not commands:
        raise DesignError("The customer kept every finish as designed.")
    return commands, offer["revision"]
