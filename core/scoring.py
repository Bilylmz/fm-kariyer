"""Rol puanı, kalite ve fırsat puanı. Bütün ağırlıklar veri/puanlama.json dosyasındadır.

Puanlar FM Kariyer'e aittir; Football Manager'ın resmî rol puanı değildir. Mantık: docs/PUANLAMA.md
"""

from bisect import bisect_right
from collections import defaultdict
from math import exp, log
from pathlib import Path
from statistics import median
import json

from core.model import ACCOMPLISHED, ATTRIBUTE_INDEX, POSITION_INDEX, POSITIONS

CONFIG = json.loads((Path(__file__).resolve().parent.parent / "veri/puanlama.json").read_text(encoding="utf-8"))
ROLES, POSITION_INFO, FORMATIONS = CONFIG["roller"], CONFIG["mevkiler"], CONFIG["dizilisler"]
GROUP = {position: group for group, positions in CONFIG["gruplar"].items() for position in positions}
WEIGHTS = {role: [(ATTRIBUTE_INDEX[name], weight) for name, weight in info["agirliklar"].items()] for role, info in ROLES.items()}
TOTALS = {role: sum(w for _, w in weights) for role, weights in WEIGHTS.items()}
FACTOR = [0.0] + [next(f for least, f in CONFIG["yeterlilik"]["basamaklar"] if rating >= least) for rating in range(1, 21)]
QUALITY, VALUE = CONFIG["kalite"], CONFIG["firsat"]
LIMITS, PRIORITY = CONFIG["siralama"], CONFIG["oncelik"]


def role_from_game(position, name):
    """Oyundaki rol adının bizdeki karşılığı; yoksa None (mevkinin ilk rolü kullanılır)."""
    return next((r for r in POSITION_INFO[position]["roller"] if name in ROLES[r]["fm"]), None)


def attribute_score(raw, role):
    """Rolün özelliklerinin ağırlıklı ortalaması, 1-100. Okunamayan özellik sıfır sayılmaz, hesaptan çıkar."""
    total = weight = 0
    for index, w in WEIGHTS[role]:
        value = raw[index]
        if value:
            total += value * w
            weight += w
    return total / weight if weight >= TOTALS[role] * .7 else None


def role_score(player, position, role):
    score = attribute_score(player.raw, role)
    return None if score is None else score * FACTOR[player.positions[POSITION_INDEX[position]]]


def best_at(player, position):
    """(rol, puan): bu mevkide en yüksek puan aldığı rol."""
    scores = [(role_score(player, position, role), role) for role in POSITION_INFO[position]["roller"]]
    score, role = max(((s, r) for s, r in scores if s is not None), default=(None, POSITION_INFO[position]["roller"][0]), key=lambda x: x[0])
    return role, score


def best_role(player):
    """(mevki, rol, puan). Yalnız en yüksek mevki notlarına bakılır; farklı mevkilerin puanları arasından seçim buna göre yapılır."""
    top = max(player.positions)
    found = []
    for i, rating in enumerate(player.positions):
        if rating == top or rating >= ACCOMPLISHED:
            role, score = best_at(player, POSITIONS[i])
            if score is not None:
                found.append((score, rating, POSITIONS[i], role))
    if not found:
        return None
    score, _, position, role = max(found)
    return position, role, score


def quality(player, score):
    """Rol puanı ile CA'nın ortalaması, 0-100."""
    return None if score is None else QUALITY["rol_puani"] * score + QUALITY["ca"] * player.ca / 2


def percent(value, low, high):
    return min(1.0, max(0.0, (value - low) / (high - low))) if high > low else float(value >= high)


class Curve:
    """Kayıttaki oyunculardan öğrenilen, kaliteye göre ortanca fiyat (ya da maaş). Kalite arttıkça azalmaz."""

    def __init__(self, pairs):
        bins = defaultdict(list)
        for q, price in pairs:
            bins[int(q // 2)].append(price)
        self.x, self.y, highest = [], [], 0.0
        for key in sorted(bins):
            if len(bins[key]) >= 5:
                highest = max(highest, log(median(bins[key])))
                self.x.append(key * 2 + 1)
                self.y.append(highest)

    def expected(self, q):
        if not self.x:
            return None
        i = bisect_right(self.x, q)
        if i == 0 or i == len(self.x):
            return exp(self.y[max(0, i - 1)])
        share = (q - self.x[i - 1]) / (self.x[i] - self.x[i - 1])
        return exp(self.y[i - 1] + share * (self.y[i] - self.y[i - 1]))


class Market:
    """Mevki gruplarına göre fiyat ve maaş eğrileri ile kalite tavanı."""

    def __init__(self, players):
        values, wages, levels = defaultdict(list), defaultdict(list), defaultdict(list)
        for p in players:
            if not p.best:
                continue
            group, q = GROUP[p.best[0]], quality(p, p.best[2])
            levels[group].append(q)
            if p.value and not p.free:
                values[group].append((q, p.value))
            if p.wage:
                wages[group].append((q, p.wage))
        self.values = {g: Curve(v) for g, v in values.items()}
        self.wages = {g: Curve(v) for g, v in wages.items()}
        # En iyi binde birin kalitesi: kalite payı burada tam puana ulaşır.
        self.ceiling = {g: sorted(v)[int(len(v) * .999)] for g, v in levels.items()}

    def cheapness(self, curve, q, price):
        """1: beklenenin 8'de biri ya da altı, 0,5: beklenen fiyat, 0: 8 katı ya da üstü."""
        expected = curve.expected(q) if curve else None
        if expected is None or price is None:
            return None, expected
        if price <= 0:
            return 1.0, expected
        return min(1.0, max(0.0, .5 + log(expected / price) / (2 * log(VALUE["ucuzluk_kat"])))), expected

    def expected_value(self, position, q):
        curve = self.values.get(GROUP[position])
        return curve.expected(q) if curve and q is not None else None

    def expected_wage(self, position, q):
        curve = self.wages.get(GROUP[position])
        return curve.expected(q) if curve and q is not None else None

    def opportunity(self, player, position, q, floor, date):
        """Fırsat puanı ve parçaları. `floor` istenen en düşük kalitedir; fiyatı bilinmeyen oyuncuya puan verilmez."""
        group = GROUP[position]
        base = floor - VALUE["kalite_tampon"]
        level = percent(q, base, max(self.ceiling.get(group, 100), floor + 1))
        value, expected_value = self.cheapness(self.values.get(group), q, player.fee)
        wage, expected_wage = self.cheapness(self.wages.get(group), q, player.wage)
        if value is None:
            return {"score": None, "quality": level, "cheap": None, "expected_value": expected_value, "expected_wage": expected_wage}
        cheap = value if wage is None else value * VALUE["deger_payi"] + wage * VALUE["maas_payi"]
        decline = VALUE["kaleci_yas_dususu" if position == "gk" else "yas_dususu"]
        age = .5 if player.age is None else 1 - percent(player.age, decline, decline + VALUE["yas_sifir"])
        growth = 0 if player.pa is None else percent(player.pa - player.ca, 0, 30)
        left = months_left(player, date)
        contract = 1.0 if player.free else 0.0 if left is None else 1.0 if left <= 6 else .6 if left <= 12 else 0.0
        extra = VALUE["ek_yas"] * age + VALUE["ek_potansiyel"] * growth + VALUE["ek_sozlesme"] * contract
        share = VALUE["ek_puan_disi"]
        score = 100 * level ** VALUE["kalite_ussu"] * cheap ** VALUE["ucuzluk_ussu"] * (share + (1 - share) * extra)
        return {"score": score, "quality": level, "cheap": cheap, "expected_value": expected_value, "expected_wage": expected_wage}


def months_left(player, date):
    return None if player.end is None or date is None else max(0, (player.end - date).days / 30.44)


def total_cost(player, years, expected_wage):
    """(tutar, tahmini mi): bedel + haftalık maaş x 52 x yıl. Serbest oyuncunun maaşı bilinmediği için benzerlerinin ortancası alınır."""
    wage = player.wage if player.wage is not None else expected_wage if player.free else None
    return (None, False) if player.fee is None or wage is None else (player.fee + wage * 52 * years, player.wage is None)
