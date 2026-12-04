"""Kayıt dosyasını okuyup uygulamanın kullandığı küçük kayıtlara indirir.

Ayrı bir süreçte çalışır: okuma sırasında gereken yüzlerce MB bellek süreçle birlikte geri verilir,
arayüz donmaz ve bozuk bir dosya uygulamayı düşüremez. Sonuç core/kayit.py biçiminde ana sürece yazılır.
"""

from collections import Counter, defaultdict
from dataclasses import asdict, fields
from pathlib import Path
import json
import os
import sys
import traceback
import warnings

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "vendor"))
import fmsave

from core.model import ATTRIBUTES, POSITIONS, Player, normalize
from core import kayit, scoring

TACTIC_POSITIONS = {0: "gk", 2: "dr", 3: "dl", 4: "dc", 7: "dm", 8: "mr", 9: "ml", 10: "mc", 11: "amr", 12: "aml", 13: "amc", 14: "stc"}
assert tuple(f.name for f in fields(fmsave.Attributes)) == ATTRIBUTES
assert tuple(f.name for f in fields(fmsave.Positions)) == POSITIONS

ERRORS = {
    fmsave.NotAFmSaveError: "Bu dosya bir Football Manager kaydı değil.",
    fmsave.CorruptSaveError: "Kayıt dosyası bozuk, eksik ya da oyun tarafından o anda yazılıyor. Oyundan yeniden kaydedip dene.",
    fmsave.UnsupportedGameError: "Bu kayıt desteklenmeyen bir oyun sürümünden. Yalnız FM26 kayıtları açılabilir.",
    fmsave.ReaderCheckError: "Kayıttaki veriler güvenilir biçimde okunamadı; yanlış bilgi göstermemek için açılmadı.",
    fmsave.SaveChangedError: "Kayıt dosyası okunurken değişti. Oyun kaydetmeyi bitirince yeniden dene.",
    MemoryError: "Kaydı açmak için yeterli bellek yok. Açık programları kapatıp yeniden dene.",
    PermissionError: "Kayıt dosyasına erişim izni yok ya da dosya başka bir program tarafından kilitli.",
    FileNotFoundError: "Kayıt dosyası bulunamadı.",
}


def error_text(error):
    for kind, text in ERRORS.items():
        if isinstance(error, kind):
            return text
    return f"Kayıt okunamadı ({type(error).__name__})."


CLAUSES = {0: "genel", 1: "kume_duserse", 2: "yukselemezse", 16: "yurt_disi", 17: "ust_lig", 18: "yurt_ici"}


def release_clauses(contract, today):
    """((tür, tutar), …). Yurt içi maddelerinde parametre, sözleşme başlangıcından sayılan süredir; süresi geçen madde alınmaz.

    Genel maddedeki parametrenin anlamı okuyucuda doğrulanmadığı için o maddeler "kosullu" yazılır ve hesaba katılmaz.
    """
    found = []
    for c in contract.clauses:
        kind = CLAUSES.get(c.kind.raw)
        if not kind or not c.value:
            continue
        if c.parameter is not None:
            if kind in ("yurt_ici", "ust_lig"):
                if contract.start is None or today is None or (today - contract.start).days > c.parameter:
                    continue
            else:
                kind = "kosullu"
        found.append((kind, c.value))
    return tuple(found)


def agreed(p, today):
    """Bugünden sonra başlayan, oyuncunun asıl kulübünden başka bir kulüple imzalanmış sözleşme."""
    home = p.loan_parent_club_uid if p.on_loan else p.club_uid
    later = [(e.start, e.club_uid) for e in p.contract.chain if e.start and today and e.start > today and e.club_uid not in (None, home)] if p.contract else []
    return min(later)[::-1] if later else None


def doubt(p, end):
    """Değerin neden güvenilmez olduğu. Bitişi okunamayan sözleşmelerde kayıttaki değer, benzerlerinin yüzlerce kat altında çıkıyor."""
    if p.transfer_value is None:
        return "yas" if p.transfer_value_state == "placeholder" else "yok"
    return "sozlesme" if end is None else None


def compact(p, today):
    contract = p.contract
    free = p.club_uid is None and p.team_id is None
    # Kulüpsüz oyuncunun okunan sözleşmesi eski kulübünündür.
    end = contract.end if contract and not free else None
    player = Player(
        id=p.uid, unique_id=p.unique_id, name=p.name or "İsim okunamadı", search=normalize(f"{p.name or ''} {p.club_name or ''} {p.club_short_name or ''}"),
        born=p.birth_date, age=p.age, nations=tuple(n for n in (p.nation_id, *p.second_nation_ids) if n is not None), height=p.height_cm,
        ca=p.ability.current, pa=p.ability.potential, reputation=p.reputation.current, club=p.club_uid, free=free, slot=p.team_slot,
        loan=p.on_loan is True, loan_from=p.loan_parent_club_uid, loan_end=p.loan_end,
        positions=bytes(min(20, getattr(p.positions, k)) for k in POSITIONS),
        # 0 "okunamadı" demektir; okuyucu bugün her özelliği verir.
        raw=bytes(min(100, max(0, getattr(p.raw_attributes, k) or 0)) for k in ATTRIBUTES),
        shown=bytes(max(0, getattr(p.attributes, k) or 0) for k in ATTRIBUTES),
        left=p.left_foot, right=p.right_foot,
        value=0 if free else p.transfer_value,
        # Okuyucu 0 maaşı, koşulları okunamayan sözleşmelerde verir; gerçek bir ücret değildir.
        wage=(contract.wage or None) if contract and not free else None, doubt=None if free else doubt(p, end),
        start=contract.start if contract and not free else None, end=end,
        clauses=release_clauses(contract, today) if contract and not free else (), agreed=agreed(p, today))
    player.best = scoring.best_role(player)
    return player


def club_reputation(club):
    """Kulüp itibarı. Kayıtta birkaç kulüpte (ör. Atlanta United) itibar yerine 1 yazar; bu dünyanın en küçük kulübü değil, bilinmeyen demektir."""
    return club.reputation if club.reputation and club.reputation > 1 else None


def leagues(save, clubs):
    """Kulüplerin ligi. Kayıt yalnız etkin liglerin puan tablosunu tutar; kalan kulüplerin ligi bilinmez."""
    names = json.loads((ROOT / "veri/ligler.json").read_text(encoding="utf-8"))
    database = {c.id: c.database_id for c in save.competitions()}
    chosen = {}
    for table in save.league_tables():
        rows = [r for r in table.rows if r.team_slot == 0 and r.club_uid in clubs]
        if table.competition_id is None or table.club_count < 10 or len(rows) < table.club_count * .6:
            continue
        nation, same = Counter(clubs[r.club_uid].nation_id for r in rows).most_common(1)[0]
        played = [r.rounds_per_venue for r in table.rows if r.rounds_per_venue is not None]
        if nation is None or same < len(rows) * .9 or not played or max(played) < table.club_count - 1:
            continue
        for r in rows:
            if r.club_uid not in chosen or chosen[r.club_uid][1] < r.played:
                chosen[r.club_uid] = (table.competition_id, r.played, nation)
    members = defaultdict(list)
    for club, (competition, _, nation) in chosen.items():
        members[competition, nation].append(clubs[club])
    result = {}
    for (competition, nation), group in members.items():
        top = [c.short_name for c in sorted(group, key=lambda c: -(club_reputation(c) or 0))[:2]]
        known = [r for r in map(club_reputation, group) if r]
        name = names.get(str(database.get(competition))) or f"Lig ({', '.join(top)}…)"
        result[competition] = {"name": name, "nation": nation, "top": top[0], "reputation": sum(known) // max(1, len(known))}
    labels = Counter((l["nation"], l["name"]) for l in result.values())
    for league in result.values():
        if labels[league["nation"], league["name"]] > 1:
            league["name"] += f" ({league['top']} grubu)"
    return result, {club: competition for club, (competition, _, _) in chosen.items()}


def tactics(save, club_ids):
    """Yönetilen kulüplerin toplu oyun dizilişleri. Mevkisi tanınmayan bir taktik hiç gösterilmez."""
    result = defaultdict(list)
    for tactic in save.tactics():
        slots = []
        for slot in tactic.slots:
            codes = [TACTIC_POSITIONS.get(p.raw) for p in slot.in_possession_positions]
            if len(codes) == 1 and codes[0]:
                slots.append((codes[0], scoring.role_from_game(codes[0], slot.in_possession_role)))
        if tactic.club_uid in club_ids and len(slots) == 11 and slots not in [t["slots"] for t in result[tactic.club_uid]]:
            result[tactic.club_uid].append({"name": tactic.name or "Kayıttaki taktik", "slots": slots})
    return dict(result)


def optional(read, fallback):
    """Yan tablolar okunamazsa oyuncular yine açılır; eksik bölüm arayüzde bilinmiyor görünür."""
    try:
        return read(), False
    except fmsave.FmsaveError:
        return fallback, True


def read(path):
    """İki parça üretir: önce oyuncular ve kulüp, ardından lig tabloları. Ligler toplam sürenin üçte birinden fazlasını alır;
    ayrı gönderildiği için uygulama onları beklemeden açılır."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        warnings.simplefilter("ignore", ResourceWarning)
        with fmsave.open(path, strict=True) as save:
            if save.info.game != "FM26":
                raise fmsave.UnsupportedGameError
            managed = [{"id": m.club_uid, "name": m.club_short_name, "manager": " ".join((m.manager_name or "").split()) or None,
                        "staff": m.manager_staff_uid} for m in save.managed_clubs()]
            ids = {m["id"] for m in managed}
            clubs = {c.uid: c for c in save.clubs()}
            players = [compact(p, save.info.game_date) for p in save.players()]
            missing = []
            nations, failed = optional(lambda: {n.nation_id: n.database_id for n in save.nations()}, {})
            missing += ["ülkeler"] * failed
            tactic_list, failed = optional(lambda: tactics(save, ids), {})
            missing += ["taktikler"] * failed
            finances, failed = optional(lambda: [asdict(row) for row in save.finances() if row.club_uid in ids], [])
            missing += ["finans"] * failed
            used = {p.club for p in players} | {p.loan_from for p in players} | {p.agreed[0] for p in players if p.agreed} | ids
            country = json.loads((ROOT / "veri/ulkeler.json").read_text(encoding="utf-8"))
            yield {
                "date": save.info.game_date, "build": save.info.build, "managed": managed, "players": players,
                "clubs": {uid: {"name": clubs[uid].short_name, "nation": clubs[uid].nation_id, "reputation": club_reputation(clubs[uid]),
                                "women": bool(clubs[uid].gender and clubs[uid].gender.raw == 1)} for uid in used if uid in clubs},
                "nations": {nation: country.get(str(code), f"Ülke #{code}") for nation, code in nations.items()},
                "tactics": tactic_list, "finances": finances, "missing": missing, "warnings": [str(w.message) for w in caught]}
            (names, members), failed = optional(lambda: leagues(save, clubs), ({}, {}))
            yield {"leagues": names, "members": members, "failed": failed}


def send(path, out, cache, key):
    """Alt süreç: parçaları ya da {"hata": Türkçe açıklama} yazar. Okuma tamamlanınca sonucu `cache` dosyasına da koyar."""
    try:
        parts = []
        for part in read(path):
            parts.append(kayit.pack(part))
            out.write(parts[-1])
            out.flush()
    except Exception as error:
        traceback.print_exc()
        out.write(kayit.pack({"hata": error_text(error)}))
        return
    temp = Path(cache).with_suffix(".tmp")
    temp.parent.mkdir(parents=True, exist_ok=True)
    temp.write_bytes(b"".join([key.encode("utf-8"), b"\n", *parts]))
    os.replace(temp, cache)
