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


CONSISTENCY = ATTRIBUTE_INDEX["consistency"]
OFFSET = {position: QUALITY["mevki_farki"].get(group, 0) for position, group in GROUP.items()}


def quality(player, position, score):
    """Rol puanı, CA ve istikrarın ağırlıklı ortalaması, 0-100. Okunamayan CA ya da istikrar sıfır sayılmaz, hesaptan çıkar."""
    if score is None:
        return None
    parts = [(QUALITY["rol_puani"], score - OFFSET[position])]
    if player.ca:
        parts.append((QUALITY["ca"], player.ca / 2))
    if player.raw[CONSISTENCY]:
        parts.append((QUALITY["istikrar"], player.raw[CONSISTENCY]))
    return sum(w * v for w, v in parts) / sum(w for w, _ in parts)


def growth(player):
    """Gelişme payı, PA - CA; PA okunamadıysa 0."""
    return max(0, player.pa - player.ca) if player.pa and player.ca else 0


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
    """Mevki gruplarına göre fiyat ve maaş eğrileri ile bütün mevkilerin ortak kalite tavanı."""

    def __init__(self, players):
        values, wages, levels = defaultdict(list), defaultdict(list), []
        for p in players:
            if not p.best:
                continue
            group, q = GROUP[p.best[0]], quality(p, p.best[0], p.best[2])
            levels.append(q)
            if p.value and not p.free and not p.doubt:
                values[group].append((q, p.value))
            if p.wage:
                wages[group].append((q, p.wage))
        self.values = {g: Curve(v) for g, v in values.items()}
        self.wages = {g: Curve(v) for g, v in wages.items()}
        # En iyi binde birin kalitesi: kalite payı burada tam puana ulaşır.
        self.ceiling = sorted(levels)[int(len(levels) * .999)] if levels else 100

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

    def opportunity(self, player, position, q, floor, date, fee, demand, years):
        """Fırsat puanı ve parçaları. `floor` istenen en düşük kalite, `demand` tahmini yeni maaştır; bedeli bilinmeyen oyuncuya puan verilmez."""
        group = GROUP[position]
        base = floor - VALUE["kalite_tampon"]
        level = percent(q, base, max(self.ceiling, floor + 1))
        value, expected_value = self.cheapness(self.values.get(group), q, fee)
        wage, expected_wage = self.cheapness(self.wages.get(group), q, demand)
        if value is None:
            return {"score": None, "quality": level, "cheap": None, "expected_value": expected_value, "expected_wage": expected_wage}
        cheap = value if wage is None else value * VALUE["deger_payi"] + wage * VALUE["maas_payi"]
        potential = percent(growth(player), 0, 30)
        left = months_left(player, date)
        contract = 1.0 if player.free else 0.0 if left is None else 1.0 if left <= 6 else .6 if left <= 12 else 0.0
        extra = VALUE["ek_potansiyel"] * potential + VALUE["ek_sozlesme"] * contract
        share = VALUE["ek_puan_disi"]
        score = 100 * level ** VALUE["kalite_ussu"] * cheap ** VALUE["ucuzluk_ussu"] * lasting(player, position, years) ** VALUE["sure_ussu"] * (share + (1 - share) * extra)
        return {"score": score, "quality": level, "cheap": cheap, "expected_value": expected_value, "expected_wage": expected_wage}


def lasting(player, position, years):
    """Planlanan yılların ne kadarında bugünkü seviyede kalacağı (varsayım). Bugünkü kaliteyi düşürmez; bir yıllık planda hep 1'dir."""
    if player.age is None:
        return 1.0
    limit = VALUE["kaleci_yas_dususu" if position == "gk" else "yas_dususu"]
    return sum(1 - min(1, max(0, player.age + i - limit) * VALUE["yil_kaybi"]) if i else 1 for i in range(years)) / years


def months_left(player, date):
    return None if player.end is None or date is None else max(0, (player.end - date).days / 30.44)
