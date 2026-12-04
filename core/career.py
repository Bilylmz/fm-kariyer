"""Açık kariyer: oyuncular, kulüpler, filtreler ve önbellekler.

Her kayıt yeni bir Career nesnesidir. Önbellekler nesnenin içinde olduğu için eski kariyerin verisi yenisine karışamaz.
"""

from collections import Counter, OrderedDict, defaultdict
from datetime import timedelta
from pathlib import Path
import json

from core import scoring, transfer
from core.model import ACCOMPLISHED, ATTRIBUTES, ATTRIBUTE_INDEX, COMPETENT, POSITIONS, normalize

LABELS = json.loads((Path(__file__).resolve().parent.parent / "veri/ozellikler.json").read_text(encoding="utf-8"))
PAGE = 60
SORTS = {
    "ca": lambda p: p.ca or None, "pa": lambda p: p.pa, "age": lambda p: p.age, "name": lambda p: p.search, "value": lambda p: p.value,
    "wage": lambda p: p.wage, "contract": lambda p: p.end, "score": lambda p: p.best and p.best[2]}


class InputError(ValueError):
    """Kullanıcıya olduğu gibi gösterilebilen hata."""


def number(args, key, least=0, most=10**12):
    text = str(args.get(key) or "").strip()
    if not text:
        return None
    try:
        value = int(text)
    except ValueError:
        raise InputError("Sayı alanlarına tam sayı yaz.") from None
    if not least <= value <= most:
        raise InputError(f"{value} değeri {least}–{most} aralığında olmalı.")
    return value


def choice(args, key, allowed):
    value = args.get(key) or None
    if value is not None and value not in allowed:
        raise InputError("Geçersiz seçim.")
    return value


class Career:
    def __init__(self, data):
        self.date, self.build = data["date"], data["build"]
        self.players, self.clubs, self.nations = data["players"], data["clubs"], data["nations"]
        self.tactics, self.all_finances = data["tactics"], data["finances"]
        self.missing, self.warnings = data["missing"], data["warnings"]
        self.managed = list({m["id"]: m for m in data["managed"]}.values())
        self.by_id = {p.id: p for p in self.players}
        women = {uid for uid, club in self.clubs.items() if club["women"]}
        self.men = [p for p in self.players if p.club not in women]
        self.market = scoring.Market(self.men)
        self.wages = transfer.Wages(self.men, self.clubs, self.date)
        self.leagues, self.members, self.leagues_ready = {}, {}, False
        self.club_id = None
        self._elite = None
        self.plan = {}  # Kadro analizindeki diziliş seçimi; kariyer dosyasından gelir.
        self._orders, self._results, self._demands = {}, OrderedDict(), {}
        if len(self.managed) == 1:
            self.select_club(self.managed[0]["id"])

    # --- Kulüp -----------------------------------------------------------------

    def select_club(self, club_id):
        if club_id not in {m["id"] for m in self.managed}:
            raise InputError("Bu kulüp kayıttaki yönetilen kulüplerden biri değil.")
        self.club_id = club_id
        self._results.clear()
        self._demands.clear()

    def add_leagues(self, data):
        self.leagues, self.members, self.leagues_ready = data["leagues"], data["members"], True
        self.missing += ["ligler"] * data["failed"]
        self._results.clear()

    @property
    def manager(self):
        return next((m for m in self.managed if m["id"] == self.club_id), None)

    def squad(self):
        return [p for p in self.players if p.club == self.club_id] if self.club_id is not None else []

    def first_team(self):
        squad = self.squad()
        first = [p for p in squad if p.slot == 0]
        return first if len(first) >= 11 else squad

    def finances(self):
        return [row for row in self.all_finances if row["club_uid"] == self.club_id]

    def budget(self):
        """Son ay sonundaki bütçeler. Kayıtta yoksa None: bütçe uydurulmaz."""
        rows = self.finances()
        if not rows:
            return None
        last = rows[-1]
        return {"month": last["month"], "transfer": last["transfer_budget_remaining"], "wage_budget": last["wage_budget_weekly"],
                "payroll": last["wage_payroll_weekly"], "wage_room": last["wage_budget_weekly"] - last["wage_payroll_weekly"]}

    # --- Transfer tahminleri ------------------------------------------------------

    def about(self, uid):
        return self.clubs.get(uid) or {}

    def price(self, p):
        """(bilinen en düşük bedel, dayanağı): serbest kalma maddeleri yönetilen kulübün ülkesine göre sayılır."""
        return transfer.price(p, self.about(self.club_id).get("nation"), self.about(p.loan_from if p.loan else p.club).get("nation"))

    def demand(self, p):
        """Oyuncunun yönetilen kulüpte isteyeceği haftalık maaş tahmini. Kulüp seçili değilse kendi kulübündeki."""
        if p.id not in self._demands:
            self._demands[p.id] = self.wages.demand(p, self.club_id if self.club_id is not None else p.loan_from if p.loan else p.club)
        return self._demands[p.id]

    def wage_reference(self):
        """Ödeyebileceğimiz maaş ölçüsü: maaş bütçesindeki boşluk ile kadrodaki en yüksek maaşın büyüğü."""
        budget = self.budget()
        return max([budget["wage_room"] if budget else 0, *(p.wage for p in self.squad() if p.wage)], default=0) or None

    def chance(self, p, fee, wage, reference, budget):
        """Gelme olasılığı tahmini; kulüp seçili değilse hesaplanmaz."""
        if self.club_id is None:
            return None, None, {}
        home = p.loan_from if p.loan else p.club
        league = lambda uid: (self.leagues.get(self.members.get(uid)) or {}).get("reputation") or None
        return transfer.chance(p, self.about(self.club_id).get("reputation"), self.about(home).get("reputation"), (league(home), league(self.club_id)),
                               wage, reference, fee, budget, self.date)

    def elite(self):
        """Üst düzey kulüp seviyesi: kayıttaki en itibarlı kulüplerin en iyi on birlerinin alt dilimindeki kalite."""
        if self._elite is None:
            squads = defaultdict(list)
            for p in self.men:
                if p.best and p.slot == 0 and not p.free:
                    squads[p.club].append(scoring.quality(p, p.best[0], p.best[2]))
            top = sorted((uid for uid in squads if len(squads[uid]) >= 11), key=lambda uid: -(self.about(uid).get("reputation") or 0))[:scoring.LIMITS["elit_kulup"]]
            levels = sorted(q for uid in top for q in sorted(squads[uid])[-11:])
            self._elite = levels[int(len(levels) * scoring.LIMITS["elit_dilim"])] if levels else self.market.ceiling * .9
        return self._elite

    # --- Satırlar ---------------------------------------------------------------

    def club_name(self, uid):
        return self.clubs[uid]["name"] if uid in self.clubs else None

    def league_name(self, player):
        league = self.leagues.get(self.members.get(player.club))
        return league["name"] if league else None

    def country(self, player):
        club = self.clubs.get(player.club)
        return self.nations.get(club["nation"]) if club else None

    def row(self, p, position=None, role=None):
        """Listelerde gösterilen bilgi. Mevki verilirse puan o mevki (ve rol) içindir."""
        if position:
            score = scoring.role_score(p, position, role) if role else None
            if not role:
                role, score = scoring.best_at(p, position)
        elif p.best:
            position, role, score = p.best
        else:
            position = role = score = None
        quality = scoring.quality(p, position, score)
        fee, basis = self.price(p)
        own = self.club_id is not None and self.club_id in (p.club, p.loan_from)
        return {"id": p.id, "name": p.name, "age": p.age, "club": "Serbest" if p.free else self.club_name(p.club) or "Kulüp okunamadı",
                "free": p.free, "loan": p.loan, "loan_from": self.club_name(p.loan_from), "country": self.country(p), "league": self.league_name(p),
                "nation": self.nations.get(p.nations[0]) if p.nations else None, "own": p.club is not None and p.club == self.club_id,
                "positions": p.codes() or p.codes(max(p.positions) or 1), "ca": p.ca, "pa": p.pa, "value": p.value, "doubt": p.doubt or ("madde" if basis == "sinirli" and not own else None), "fee": fee, "fee_basis": basis,
                "wage": p.wage, "end": p.end, "position": position, "role": role and scoring.ROLES[role]["ad"], "role_id": role,
                "score": rounded(score), "quality": rounded(quality)}

    def profile(self, p):
        roles = []
        for code in p.codes(COMPETENT) or p.codes(max(p.positions) or 1):
            for role in scoring.POSITION_INFO[code]["roller"]:
                score = scoring.role_score(p, code, role)
                if score is not None:
                    roles.append({"position": code, "role": scoring.ROLES[role]["ad"], "score": rounded(score)})
        roles.sort(key=lambda r: -r["score"])
        quality = scoring.quality(p, p.best[0], p.best[2]) if p.best else None
        fee, own, budget = self.price(p)[0], self.club_id is not None and self.club_id in (p.club, p.loan_from), self.budget()
        demand = None if own else self.demand(p)
        score, level, parts = (None, None, {}) if own else self.chance(p, fee, demand, self.wage_reference(), budget and budget["transfer"])
        return {**self.row(p), "clauses": p.clauses, "agreed": p.agreed and {"club": self.club_name(p.agreed[0]), "date": p.agreed[1]},
                "demand": demand, "demand_range": demand and [round(demand * k) for k in transfer.WAGE["aralik"]],
                "chance": rounded(score), "chance_level": level, "chance_parts": {k: round(v, 2) for k, v in parts.items()}, "born": p.born, "height": p.height, "foot": p.foot, "nations": [self.nations.get(n) for n in p.nations],
                "loan_end": p.loan_end, "goalkeeper": p.rating("gk") >= COMPETENT, "attributes": {name: value or None for name, value in zip(ATTRIBUTES, p.shown)}, "roles": roles,
                "ratings": {code: p.rating(code) for code in POSITIONS if p.rating(code) >= 5},
                "expected_value": self.market.expected_value(p.best[0], quality) if p.best else None,
                "expected_wage": self.market.expected_wage(p.best[0], quality) if p.best else None}

    def player(self, value):
        try:
            player = self.by_id.get(int(value))
        except (TypeError, ValueError):
            raise InputError("Geçersiz oyuncu kimliği.") from None
        if not player:
            raise InputError("Oyuncu bu kayıtta bulunamadı.")
        return player

    def several(self, args):
        ids = list(dict.fromkeys(filter(None, str(args.get("ids") or "").split(","))))
        if not 1 <= len(ids) <= 5:
            raise InputError("Karşılaştırmak için 1–5 oyuncu seç.")
        return [self.player(i) for i in ids]

    # --- Arama ------------------------------------------------------------------

    def options(self):
        """Filtre menülerinin içeriği; yalnız kayıtta gerçekten bulunanlar."""
        countries, nationalities = Counter(), Counter()
        for p in self.players:
            club = self.clubs.get(p.club)
            if club and club["nation"] is not None:
                countries[club["nation"]] += 1
            nationalities.update(p.nations)
        named = lambda found: sorted(({"id": i, "name": self.nations.get(i, f"Ülke #{i}"), "count": n} for i, n in found.items()), key=lambda x: normalize(x["name"]))
        leagues = sorted(({"id": i, "name": l["name"], "country": self.nations.get(l["nation"]), "country_id": l["nation"]} for i, l in self.leagues.items()),
                         key=lambda l: (normalize(l["country"] or ""), -self.leagues[l["id"]]["reputation"]))
        return {"countries": named(countries), "nationalities": named(nationalities), "leagues": leagues, "leagues_ready": self.leagues_ready,
                "clubs": sorted({c["name"] for c in self.clubs.values() if c["name"]}, key=normalize),
                "positions": {code: {"name": info["ad"], "short": info["kisa"], "roles": {role: scoring.ROLES[role]["ad"] for role in info["roller"]}}
                              for code, info in scoring.POSITION_INFO.items()}, "attributes": LABELS}

    def order(self, sort, descending):
        """Bütün oyuncular istenen sırada; bilinmeyen değerler iki yönde de sonda. Her sıra bir kez hesaplanır."""
        key = (sort, descending)
        if key not in self._orders:
            value = SORTS[sort]
            by_ability = sorted(self.players, key=lambda p: -p.ca)
            known = sorted((p for p in by_ability if value(p) is not None), key=value, reverse=descending)
            self._orders[key] = known + [p for p in by_ability if value(p) is None]
        return self._orders[key]

    def filters(self, args):
        tests = []
        query = normalize(args.get("q", "").strip())
        if query:
            tests.append(lambda p: query in p.search)
        club = normalize(args.get("club", "").strip())
        if club:
            names = {uid: normalize(c["name"] or "") for uid, c in self.clubs.items()}
            exact = {uid for uid, name in names.items() if name == club}
            found = exact or {uid for uid, name in names.items() if club in name}
            tests.append(lambda p: p.club in found)
        country, league, nation = number(args, "country"), number(args, "league"), number(args, "nation")
        if country is not None:
            inside = {uid for uid, c in self.clubs.items() if c["nation"] == country}
            tests.append(lambda p: p.club in inside)
        if league is not None:
            tests.append(lambda p: self.members.get(p.club) == league)
        if nation is not None:
            tests.append(lambda p: nation in p.nations)
        least = number(args, "fit", 1, 20) or ACCOMPLISHED
        for key in ("position", "position2"):
            code = choice(args, key, POSITIONS)
            if code:
                index = POSITIONS.index(code)
                tests.append(lambda p, index=index: p.positions[index] >= least)
        for key, field, most in (("age", "age", 60), ("ca", "ca", 200), ("pa", "pa", 200), ("value", "value", 10**12), ("wage", "wage", 10**12)):
            low, high = number(args, "min_" + key, 0, most), number(args, "max_" + key, 0, most)
            if low is not None and high is not None and low > high:
                raise InputError("Alt sınır üst sınırdan büyük olamaz.")
            if low is not None:
                tests.append(lambda p, field=field, low=low: (v := getattr(p, field)) is not None and v >= low)
            if high is not None:
                tests.append(lambda p, field=field, high=high: (v := getattr(p, field)) is not None and v <= high)
        months = number(args, "ends", 0, 120)
        if months is not None:
            if self.date is None:
                raise InputError("Oyun tarihi okunamadığı için sözleşme süresi hesaplanamıyor.")
            last = self.date + timedelta(days=round(months * 30.44))
            tests.append(lambda p: p.end is not None and p.end <= last)
        status = choice(args, "status", ("free", "loan", "club"))
        if status:
            tests.append({"free": lambda p: p.free, "loan": lambda p: p.loan, "club": lambda p: not p.free and not p.loan}[status])
        foot = choice(args, "foot", ("left", "right", "both"))
        if foot:
            tests.append(lambda p: p.foot in (foot, "both"))
        for part in filter(None, args.get("attributes", "").split(",")):
            name, _, limit = part.partition(":")
            if name not in ATTRIBUTE_INDEX:
                raise InputError("Geçersiz özellik filtresi.")
            index, limit = ATTRIBUTE_INDEX[name], number({"limit": limit}, "limit", 1, 20) or 1
            tests.append(lambda p, index=index, limit=limit: p.shown[index] >= limit)
        return tests

    def find(self, args):
        """Süzülmüş ve sıralanmış oyuncular. Son aramalar saklanır; sayfa değiştirmek yeniden arama yapmaz."""
        key = tuple(sorted((k, v) for k, v in args.items() if v and k != "page"))
        if key not in self._results:
            sort = choice(args, "sort", SORTS) or "ca"
            descending = args.get("dir", "asc" if sort in ("wage", "age", "name", "contract", "value") else "desc") == "desc"
            position, role = self.position_role(args)
            rows = self.order(sort, descending)
            if args.get("scope") == "squad":
                rows = [p for p in rows if self.club_id is not None and p.club == self.club_id]
            for test in self.filters(args):
                rows = [p for p in rows if test(p)]
            if sort == "score" and position:
                scores = {p.id: self.score_at(p, position, role) or 0 for p in rows}
                rows = sorted(rows, key=lambda p: scores[p.id], reverse=descending)
            self._results[key] = rows
            if len(self._results) > 12:
                self._results.popitem(last=False)
        self._results.move_to_end(key)
        return self._results[key]

    def search(self, args):
        rows, page = self.find(args), number(args, "page", 0, 10**6) or 0
        page = min(page, max(0, (len(rows) - 1) // PAGE))
        position, role = self.position_role(args)
        return {"total": len(rows), "page": page, "size": PAGE, "rows": [self.row(p, position, role) for p in rows[page * PAGE:(page + 1) * PAGE]]}

    @staticmethod
    def position_role(args):
        position = choice(args, "position", POSITIONS)
        role = args.get("role") or None
        if role and (not position or role not in scoring.POSITION_INFO[position]["roller"]):
            raise InputError("Bu rol seçili mevkide yok.")
        return position, role

    @staticmethod
    def score_at(p, position, role=None):
        return scoring.role_score(p, position, role) if role else scoring.best_at(p, position)[1]


def rounded(value):
    return None if value is None else round(value, 1)
