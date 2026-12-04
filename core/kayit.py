"""Okunan kaydın süreçler arasında ve önbellekte taşınan biçimi: her parça tek satır JSON.

Yalnız veri taşır; pickle'ın tersine, değiştirilmiş bir dosya açılırken kod çalıştıramaz.
"""

from datetime import date
import json

from core.model import Player

DATES = ("born", "loan_end", "start", "end")
BYTES = ("positions", "raw", "shown")
# Anahtarı sayı olan sözlükler; JSON anahtarları yazıya çevirdiği için ikili liste olarak yazılır.
NUMBERED = ("clubs", "nations", "tactics", "leagues", "members")


def day(value):
    return None if value is None else date.fromordinal(value)


def pack(part):
    part = dict(part)
    for key in NUMBERED:
        if key in part:
            part[key] = list(part[key].items())
    if "players" in part:
        part["date"] = part["date"] and part["date"].toordinal()
        part["finances"] = [{**row, "month": row["month"].toordinal()} for row in part["finances"]]
        part["players"] = [[v.toordinal() if k in DATES and v else v.decode("latin-1") if k in BYTES else [v[0], v[1].toordinal()] if k == "agreed" and v else v
                            for k in Player.__slots__ for v in (getattr(p, k),)] for p in part["players"]]
    return json.dumps(part, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "surrogatepass") + b"\n"


def player(values):
    result = Player.__new__(Player)
    for key, value in zip(Player.__slots__, values, strict=True):
        if value is not None:
            if key in DATES:
                value = day(value)
            elif key in BYTES:
                value = value.encode("latin-1")
            elif key == "agreed":
                value = value[0], day(value[1])
            elif isinstance(value, list):
                value = tuple(value)
        setattr(result, key, value)
    return result


def unpack(line):
    """Bir satırdan parça. Yarım ya da bozuk satırda ValueError (ya da alt türü) verir."""
    part = json.loads(line.decode("utf-8", "surrogatepass"))
    if not isinstance(part, dict):
        raise ValueError("beklenmeyen biçim")
    for key in NUMBERED:
        if key in part:
            part[key] = dict(part[key])
    if "players" in part:
        part["date"] = day(part["date"])
        for row in part["finances"]:
            row["month"] = day(row["month"])
        part["players"] = [player(values) for values in part["players"]]
        for plans in part["tactics"].values():
            for plan in plans:
                plan["slots"] = [tuple(slot) for slot in plan["slots"]]
    return part
