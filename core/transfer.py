"""Transferin gerçekçi tarafı: bilinen en düşük bedel, tahmini yeni maaş ve gelme olasılığı.

Kayıtta kulübün isteyeceği bedel, oyuncunun maaş isteği ve gelme isteği yoktur. Buradaki maaş ve olasılık tahmindir;
sınırları veri/puanlama.json, dayanakları docs/PUANLAMA.md içindedir.
"""

from collections import defaultdict
from math import exp, log

from core.scoring import CONFIG, months_left, percent

WAGE, CHANCE = CONFIG["maas_tahmini"], CONFIG["gelme"]
LEVELS = [(least, name) for name, least in CHANCE["duzeyler"].items()]


def price(player, buyer_nation=None, seller_nation=None):
    """(bedel, dayanağı). Bedel, kayıttan doğrulanabilen en düşük tutardır; kulübün isteyeceği fiyat değildir.

    Serbest kalma maddesi ancak bizim için geçerliyse sayılır: genel madde herkese, yurt dışı maddesi başka ülkenin kulübüne,
    yurt içi maddesi aynı ülkenin kulübüne açıktır. Küme düşme gibi koşullu maddeler sayılmaz.

    Oyun piyasa değerini maddeyle sınırlar. Değer, bize kapalı bir maddenin tutarına dayanmışsa gerçek düzeyi bilinmez;
    dayanak "sinirli" olur ve bedel doğrulanamamış sayılır.
    """
    if player.free:
        return 0, "serbest"
    value = None if player.doubt else player.value
    allowed = {"genel"}
    if buyer_nation is not None and seller_nation is not None:
        allowed.add("yurt_ici" if buyer_nation == seller_nation else "yurt_disi")
    clause = min((amount for kind, amount in player.clauses if kind in allowed), default=None)
    capped = value is not None and any(kind not in allowed and amount * .99 <= value <= amount * 1.01 for kind, amount in player.clauses)
    if clause is not None and (value is None or capped or clause <= value):
        return clause, "madde"
    return (None, "sinirli") if capped else (value, None if value is None else "deger")


def solve(rows, targets):
    """En küçük kareler: normal denklemler, Gauss yöntemi."""
    n = len(rows[0])
    m = [[sum(r[i] * r[j] for r in rows) + (1e-6 if i == j else 0) for j in range(n)] + [sum(r[i] * t for r, t in zip(rows, targets))] for i in range(n)]
    for i in range(n):
        k = max(range(i, n), key=lambda row: abs(m[row][i]))
        m[i], m[k] = m[k], m[i]
        m[i] = [x / m[i][i] for x in m[i]]
        for k in range(n):
            if k != i:
                m[k] = [a - m[k][i] * b for a, b in zip(m[k], m[i])]
    return [row[-1] for row in m]


class Wages:
    """Son bir yılda imzalanan sözleşmelerden öğrenilen haftalık maaş: CA, itibar, yaş, kulübün itibarı, ülkesi ve kendi maaş düzeyi."""

    def __init__(self, players, clubs, date):
        self.clubs, self.weights, sample = clubs, None, []
        for p in players:
            if date and p.wage and p.start and 0 <= (date - p.start).days <= WAGE["gun"] and p.age is not None and p.age >= WAGE["en_az_yas"] and p.ca >= WAGE["en_az_ca"]:
                club = p.loan_from if p.loan else p.club
                row = self.features(p, club)
                if row:
                    sample.append((row, log(p.wage), club))
        if len(sample) < WAGE["en_az_ornek"]:
            return
        self.weights = solve([row for row, _, _ in sample], [y for _, y, _ in sample])
        self.nations = self.effects(sample, lambda club: clubs[club]["nation"], WAGE["ulke_buzulme"], lambda club: 0)
        self.own = self.effects(sample, lambda club: club, WAGE["kulup_buzulme"], lambda club: self.nations.get(clubs[club]["nation"], 0))

    def effects(self, sample, key, shrink, known):
        found = defaultdict(list)
        for row, y, club in sample:
            found[key(club)].append(y - self.base(row) - known(club))
        return {k: sum(v) / (len(v) + shrink) for k, v in found.items()}

    def features(self, p, club):
        reputation = (self.clubs.get(club) or {}).get("reputation")
        if not reputation or not p.ca or p.reputation is None or p.age is None:
            return None
        values = p.ca / 100, p.reputation / 1000, reputation / 1000, p.age / 10
        return [1.0, *values, *(v * v for v in values)]

    def base(self, row):
        return sum(a * b for a, b in zip(self.weights, row))

    def demand(self, p, club):
        """Oyuncunun `club` kulübünde isteyeceği haftalık maaş tahmini; hesaplanamazsa bugünkü maaşı, o da yoksa None.

        Bugünkü maaşı tahminden düşükse (eski ya da genç sözleşmesi) tahmin geçerlidir; yüksekse oyuncu ondan kolay vazgeçmez, ikisi harmanlanır.
        """
        row = self.features(p, club) if self.weights else None
        if not row:
            return p.wage
        model = self.base(row) + self.nations.get(self.clubs[club]["nation"], 0) + self.own.get(club, 0)
        if p.wage and log(p.wage) > model:
            model += WAGE["bugunku_pay"] * (log(p.wage) - model)
        return round(exp(model))


def chance(p, ours, theirs, leagues=(None, None), wage=None, wage_reference=None, fee=None, budget=None, date=None):
    """(0-100 puan, düzey, parçalar). Bir tahmindir: oyuncunun gelme isteği kayıtta yoktur.

    Tek bir itibar sınırı yoktur. `ours` ve `theirs` kulüp itibarları, `leagues` (onların ligi, bizim ligimiz) itibarlarıdır.
    Bilinmeyen parça hesaptan çıkar; puan kalanların ağırlıklı ortalamasıdır.
    """
    parts, older = {}, max(0, min(CHANCE["yas_ust"], p.age or 0) - CHANCE["yas"]) * CHANCE["yas_payi"]
    if ours and p.reputation is not None:
        low, high = CHANCE["oyuncu_farki"]
        parts["itibar"] = 1 - percent(p.reputation - ours, low, high + older)
    if p.free:
        parts["kulup"] = 1.0
    elif ours and theirs:
        parts["kulup"] = 1 - percent(theirs - ours, 0, CHANCE["kulup_farki"] + older)
    if None not in leagues:
        parts["lig"] = 1 - percent(leagues[0] - leagues[1], 0, CHANCE["lig_farki"])
    if wage is not None and wage_reference:
        parts["maas"] = 1 - percent(wage / wage_reference, *CHANCE["maas_orani"])
    if fee is not None and budget:
        parts["bedel"] = 1 - percent(fee / budget, *CHANCE["bedel_orani"])
    left = months_left(p, date)
    if p.free or left is not None:
        parts["sozlesme"] = 1.0 if p.free else next((share for months, share in CHANCE["sozlesme"] if left <= months), 0.0)
    if "itibar" not in parts:
        return None, None, {}
    weights = CHANCE["agirliklar"]
    score = 100 * sum(weights[k] * v for k, v in parts.items()) / sum(weights[k] for k in parts)
    return score, next(name for least, name in LEVELS if score >= least), parts
