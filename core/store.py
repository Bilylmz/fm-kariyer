"""Kullanıcının kendi verisi: takip listeleri, notlar, diziliş seçimi ve ayarlar. Hepsi bu bilgisayarda kalır.

Her kariyerin ayrı dosyası vardır. Menajer adı ve numarası iki ayrı kariyerde aynı olabilir; bu yüzden dosyada gençlerden bir
örnek (numara, doğum tarihi, PA) de tutulur. PA aynı kariyerde değişmez, başka kariyerde üretilen gençler başkadır.
"""

import json
import os
from pathlib import Path
import re
import uuid

from core.career import InputError
from core.model import POSITIONS, normalize

FOLDER = Path(os.environ["LOCALAPPDATA"]) / "FM Kariyer"
SAMPLE, MAX_LISTS, MAX_ITEMS, MAX_NOTE, MAX_HISTORY = 200, 20, 500, 2000, 60
TRACKED = ("ca", "pa", "value", "wage")


def write(path, value):
    """Yarım dosya kalmasın: önce geçici dosyaya yazılır, sonra yerine konur."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temp, path)


def read(path):
    """Dosya yoksa None. Bozuk dosya silinmez, '.bozuk' adıyla kenara alınır."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(value, dict):
            return value
    except FileNotFoundError:
        return None
    except ValueError:
        pass
    os.replace(path, path.with_suffix(".bozuk"))
    return None


def check_settings(body):
    rate = body.get("rate")
    if body.get("currency") not in ("GBP", "EUR") or isinstance(rate, bool) or not isinstance(rate, (int, float)) or not .1 <= rate <= 10:
        raise InputError("Kur 0,1 ile 10 arasında bir sayı olmalı.")
    return {"currency": body["currency"], "rate": rate}


def load_settings():
    try:
        return check_settings(read(FOLDER / "ayarlar.json") or {})
    except InputError:
        return {"currency": "GBP", "rate": 1.157}


def save_settings(body):
    settings = check_settings(body)
    write(FOLDER / "ayarlar.json", settings)
    return settings


def fingerprint(career):
    young = sorted((p for p in career.players if p.age is not None and p.age <= 19), key=lambda p: p.id)
    return [[p.id, str(p.born), p.pa] for p in young[::max(1, len(young) // SAMPLE)][:SAMPLE]]


def same_career(sample, career):
    found = [(born, pa, career.by_id[uid]) for uid, born, pa in sample if uid in career.by_id]
    return len(found) >= max(1, len(sample) * .2) and sum(str(p.born) == born and p.pa == pa for born, pa, p in found) >= len(found) * .9


class Store:
    def __init__(self, career):
        self.career = career
        who = career.managed[0] if career.managed else {"manager": None, "staff": None}
        base = re.sub(r"[^a-z0-9]+", "-", f"{normalize(who['manager'] or 'kariyer')}-{who['staff'] or 0}").strip("-")
        number = 1
        while True:
            self.path = FOLDER / "kariyerler" / f"{base}{'' if number == 1 else f'-{number}'}.json"
            data = read(self.path)
            if data is None or same_career(data["sample"], career):
                break
            number += 1
        self.data = data or {"lists": [{"id": "ana", "name": "Takip listem"}], "items": [], "plans": {}, "club": None}
        self.data["sample"] = fingerprint(career)
        if career.club_id is None and self.data["club"] in {m["id"] for m in career.managed}:
            career.select_club(self.data["club"])
        career.plan = self.data["plans"].get(str(career.club_id), {})
        self.snapshot()
        if data:
            self.save()

    def save(self):
        self.data["club"] = self.career.club_id
        write(self.path, self.data)

    def select_club(self, club_id):
        self.career.select_club(club_id)
        self.career.plan = self.data["plans"].get(str(club_id), {})
        self.save()

    def set_plan(self, plan):
        self.career.plan = self.data["plans"][str(self.career.club_id)] = plan
        self.save()

    # --- Takip listesi ------------------------------------------------------------

    def match(self, item):
        """Oyun boşalan numaraları yeniden kullanabilir; doğum tarihi de tutmalıdır."""
        p = self.career.by_id.get(item["id"])
        if p and str(p.born) == item["born"]:
            return p
        return next((p for p in self.career.players if p.unique_id is not None and p.unique_id == item["unique_id"] and str(p.born) == item["born"]), None)

    def today(self, p):
        return {"date": str(self.career.date), **{key: getattr(p, key) for key in TRACKED}}

    def snapshot(self):
        """Yeni bir oyun tarihinde, takip edilen her oyuncunun o günkü değerleri geçmişe eklenir."""
        for item in self.data["items"]:
            p = self.match(item)
            if p and all(past["date"] != str(self.career.date) for past in item["history"]):
                item["history"] = sorted([*item["history"], self.today(p)], key=lambda past: past["date"])[-MAX_HISTORY:]

    def lists(self):
        rows, order = [], {code: i for i, code in enumerate(POSITIONS)}
        for item in self.data["items"]:
            p = self.match(item)
            before = [past for past in item["history"] if past["date"] < str(self.career.date)] if p else []

            def change(past):
                return {"date": past["date"], **{k: getattr(p, k) - past[k] if getattr(p, k) is not None and past[k] is not None else None for k in TRACKED}}
            rows.append({**{key: item[key] for key in ("key", "list", "name", "note", "priority", "added")}, "player": self.career.row(p) if p else None,
                         "last": item["history"][-1], "since_last": change(before[-1]) if before else None, "since_added": change(before[0]) if before else None})
        rows.sort(key=lambda r: (order[r["player"]["position"]] if r["player"] else 99, r["priority"], normalize(r["name"])))
        return {"lists": self.data["lists"], "items": rows}

    def change(self, body):
        """Takip listesindeki tek bir işlem; kaydeder ve yeni durumu döndürür."""
        action, lists, items = body.get("action"), self.data["lists"], self.data["items"]
        known = [entry["id"] for entry in lists]
        if action in ("add", "rename-list", "delete-list") and body.get("list") not in known:
            raise InputError("Takip listesi bulunamadı.")
        if action == "add":
            p = self.career.player(body.get("id"))
            if any(i["list"] == body["list"] and self.match(i) is p for i in items):
                raise InputError(f"{p.name} bu listede zaten var.")
            if len(items) >= MAX_ITEMS:
                raise InputError(f"En fazla {MAX_ITEMS} oyuncu takip edilebilir.")
            items.append({"key": uuid.uuid4().hex[:12], "list": body["list"], "id": p.id, "unique_id": p.unique_id, "name": p.name, "born": str(p.born),
                          "added": str(self.career.date), "note": "", "priority": 2, "history": [self.today(p)]})
        elif action in ("update", "remove"):
            item = next((i for i in items if i["key"] == body.get("key")), None)
            if not item:
                raise InputError("Kayıt bulunamadı.")
            if action == "remove":
                items.remove(item)
            else:
                new = {key: body.get(key, item[key]) for key in ("note", "priority", "list")}
                if not isinstance(new["note"], str) or len(new["note"]) > MAX_NOTE:
                    raise InputError(f"Not en fazla {MAX_NOTE} karakter olabilir.")
                if new["priority"] not in (1, 2, 3) or new["list"] not in known:
                    raise InputError("Geçersiz seçim.")
                item.update(new)
        elif action in ("new-list", "rename-list"):
            name = " ".join(str(body.get("name") or "").split())
            if not 1 <= len(name) <= 60:
                raise InputError("Liste adı 1–60 karakter olmalı.")
            if action == "rename-list":
                lists[known.index(body["list"])]["name"] = name
            elif len(lists) >= MAX_LISTS:
                raise InputError(f"En fazla {MAX_LISTS} liste açılabilir.")
            else:
                lists.append({"id": uuid.uuid4().hex[:8], "name": name})
        elif action == "delete-list":
            if len(lists) == 1:
                raise InputError("Son liste silinemez.")
            del lists[known.index(body["list"])]
            self.data["items"] = [i for i in items if i["list"] != body["list"]]
        else:
            raise InputError("Geçersiz işlem.")
        self.save()
        return self.lists()
