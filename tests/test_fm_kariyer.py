"""python -X utf8 -m unittest discover tests

Testler yapay oyuncularla çalışır; depoda kariyer verisi yoktur. Gerçek bir kayıtla da denemek için:
FM_KAYIT ortam değişkenine FM26 kaydının yolunu yaz.
"""

import csv
from datetime import date, timedelta
import http.client
import io
import json
import os
from pathlib import Path
import pickle
import random
import sys
import tempfile
import threading
import time
import unittest
import warnings

TEMP = tempfile.TemporaryDirectory()
os.environ["LOCALAPPDATA"] = TEMP.name
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app
from core import export, kayit, scoring, scout, squad, store, transfer
from core.career import Career, InputError, SORTS
from core.model import ATTRIBUTES, POSITIONS, Player, normalize

TODAY, POUND = date(2028, 1, 15), {"currency": "GBP", "rate": 1.157}
REAL = os.environ.get("FM_KAYIT")


def player(uid, position="mc", level=60, **changes):
    """Bütün özellikleri `level` olan oyuncu; değeri ve maaşı kalitesiyle katlanarak artar."""
    price = 2 ** ((level - 40) / 3) * 10_000
    values = dict(
        id=uid, unique_id=uid + 10_000_000, name=f"Oyuncu {uid}", born=date(2002, 1, 1) + timedelta(days=uid % 900), age=25, nations=(1,), height=180, ca=level * 2, pa=level * 2,
        reputation=5000, club=2, free=False, slot=0, loan=False, loan_from=None, loan_end=None, positions=bytes(20 if p == position else 1 for p in POSITIONS),
        raw=bytes([level] * len(ATTRIBUTES)), shown=bytes([max(1, round(level / 5))] * len(ATTRIBUTES)), left=5, right=20, value=round(price), wage=round(price / 500), doubt=None,
        start=date(2025, 7, 1), end=date(2031, 6, 30), clauses=(), agreed=None)
    values.update(changes)
    if values["value"] is None:
        values["doubt"] = values["doubt"] or "yok"
    values.setdefault("search", normalize(values["name"]))
    result = Player(**values)
    result.best = scoring.best_role(result)
    return result


def career(extra=(), managed=((1, "Bizim FK"),), seed=1, today=TODAY, manager="Deneme HOCA"):
    """Kulüp 1 bizim: 60 seviyesinde iki on bir. Kulüp 2: her mevkide 30-85 seviyesinde piyasa."""
    roll, players = random.Random(seed), []
    eleven = scoring.FORMATIONS["4-2-3-1"]
    for i, position in enumerate(eleven * 2):
        players.append(player(100 + i, position, 60 if i < 11 else 52, club=1))
    uid = 1000
    for position in set(eleven):
        for _ in range(150):
            uid += 1
            players.append(player(uid, position, roll.randint(30, 85), age=roll.randint(17, 34), born=date(2000, 1, 1) + timedelta(days=roll.randint(0, 3000))))
    players += extra
    clubs = {i: {"name": name, "nation": 1, "reputation": 5000, "women": i == 9} for i, name in ((1, "Bizim FK"), (2, "Piyasa SK"), (3, "Öteki FK"), (9, "Kadınlar"))}
    finance = [{"club_uid": club, "month": date(2027, 12, 1), "transfer_budget_remaining": club * 1_000_000, "wage_budget_weekly": 50_000, "wage_payroll_weekly": 40_000,
                "balance": 5, "total_income": 3, "total_expenditure": 2, "net": 1, "net_transfers": 0, "wage_bill": 1} for club in (1, 3)]
    return Career({"date": today, "build": "26.0.0", "managed": [{"id": i, "name": name, "manager": manager, "staff": 77} for i, name in managed], "players": players,
                   "clubs": clubs, "nations": {1: "Türkiye", 2: "İtalya"}, "tactics": {}, "finances": finance, "missing": [], "warnings": []})


class Clubs(unittest.TestCase):
    def test_single_club_is_chosen(self):
        self.assertEqual(career().club_id, 1)

    def test_several_clubs_wait_for_the_user(self):
        c = career(managed=((1, "Bizim FK"), (3, "Öteki FK")), extra=[player(5, "gk", club=3)])
        self.assertIsNone(c.club_id)
        self.assertEqual((c.squad(), c.finances(), c.budget()), ([], [], None))
        self.assertRaises(InputError, squad.analyse, c)
        c.select_club(3)
        self.assertEqual([p.id for p in c.squad()], [5])
        self.assertEqual(c.budget()["transfer"], 3_000_000)
        c.select_club(1)
        self.assertEqual(c.search({"scope": "squad"})["total"], 22)
        self.assertRaises(InputError, c.select_club, 2)

    def test_no_managed_club(self):
        c = career(managed=())
        self.assertIsNone(c.club_id)
        self.assertTrue(scout.scout(c, {}, POUND)["rows"])


class Scores(unittest.TestCase):
    def test_scale_and_consistency(self):
        for position, info in scoring.POSITION_INFO.items():
            for role in info["roller"]:
                low, high, top = (scoring.role_score(player(1, position, n), position, role) for n in (20, 60, 100))
                self.assertAlmostEqual(low, 20)
                self.assertAlmostEqual(high, 60)
                self.assertAlmostEqual(top, 100)

    def test_config_is_complete(self):
        self.assertEqual(set(scoring.POSITION_INFO), set(POSITIONS))
        self.assertEqual(set(scoring.GROUP), set(POSITIONS))
        for role in scoring.ROLES.values():
            self.assertLessEqual(set(role["agirliklar"]), set(ATTRIBUTES))
        for slots in scoring.FORMATIONS.values():
            self.assertEqual((len(slots), slots.count("gk")), (11, 1))

    def test_missing_attribute_is_not_zero(self):
        p = player(1, "stc", 70)
        p.raw = bytes(0 if name == "pace" else 70 for name in ATTRIBUTES)
        self.assertAlmostEqual(scoring.role_score(p, "stc", "santrfor"), 70)
        p.raw = bytes(len(ATTRIBUTES))
        self.assertIsNone(scoring.role_score(p, "stc", "santrfor"))

    def test_position_familiarity_matters(self):
        p = player(1, "mc", 70)
        self.assertLess(scoring.best_at(p, "stc")[1], scoring.best_at(p, "mc")[1])

    def test_potential_does_not_change_quality(self):
        a, b = player(1, "mc", 60, pa=120), player(2, "mc", 60, pa=200)
        self.assertEqual(scoring.quality(a, *a.best[::2]), scoring.quality(b, *b.best[::2]))


class Scouting(unittest.TestCase):
    def test_cheap_but_poor_players_never_lead(self):
        poor = [player(50_000 + i, "dc", 45, value=0, wage=1) for i in range(50)]
        rows = scout.scout(career(poor), {"mode": "firsat"}, POUND)["rows"]
        self.assertFalse({p.id for p in poor} & {r["id"] for r in rows})
        self.assertTrue(all(r["quality"] >= 59.9 for r in rows))

    def test_older_hidden_quality_is_found(self):
        gem = player(60_000, "dl", 80, value=60_000, wage=900, age=31)
        first = scout.scout(career([gem]), {"mode": "firsat"}, POUND)["rows"][0]
        self.assertEqual(first["id"], gem.id)
        self.assertIn("ortanca", first["reason"])

    def test_budget_wage_and_unknown_prices(self):
        c = career([player(70_000, "dc", 80, value=None, doubt="yas", wage=100), player(70_001, "dc", 80, value=1000, wage=None), player(70_002, "dc", 80, value=10, doubt="sozlesme", end=None, wage=100),
                    player(70_003, "dc", 45, value=None, wage=100)])
        result = scout.scout(c, {"mode": "kalite", "budget": "2000000", "max_wage": "5000"}, POUND)
        self.assertTrue(result["rows"])
        self.assertTrue(all(r["fee"] <= 2_000_000 and r["demand"] <= 5000 for r in result["rows"]))
        # Kaliteli ama bedeli ya da maaşı doğrulanamayanlar kaybolmaz; ayrı listededir ve bütçeye uygun sayılmaz.
        self.assertEqual({r["id"] for r in result["uncertain"]}, {70_000, 70_001, 70_002})
        self.assertTrue(all(r["opportunity"] is None and r["cost"] is None for r in result["uncertain"] if r["id"] != 70_001))
        self.assertIn("bedelsiz demek değildir", next(r["reason"] for r in result["uncertain"] if r["id"] == 70_000))
        unlimited = {r["id"]: r for r in scout.scout(c, {"mode": "kalite", "position": "dc"}, POUND)["rows"]}
        self.assertIsNone(unlimited[70_000]["opportunity"])
        self.assertIsNone(unlimited[70_001]["cost"])
        self.assertNotIn(70_000, {r["id"] for r in scout.scout(c, {"mode": "firsat"}, POUND)["rows"]})

    def test_extra_shares_change_budget_and_cost(self):
        c = career([player(70_100, "dc", 80, value=1_000_000, wage=1000)])
        find = lambda **args: next((r for r in scout.scout(c, {"mode": "kalite", "position": "dc", "budget": "1200000", "years": "2", **args}, POUND)["rows"] if r["id"] == 70_100), None)
        plain, more = find(), find(fee_extra="20", wage_extra="50")
        self.assertEqual(plain["cost"], 1_000_000 + plain["demand"] * 104)
        self.assertEqual((more["fee"], more["demand"]), (1_200_000, round(plain["demand"] * 1.5)))
        self.assertIsNone(find(fee_extra="21"))

    def test_signed_elsewhere_is_not_a_target(self):
        c = career([player(70_200, "dc", 85, agreed=(3, TODAY + timedelta(days=100)))])
        result = scout.scout(c, {"mode": "kalite", "position": "dc"}, POUND)
        self.assertNotIn(70_200, {r["id"] for r in result["rows"]})
        self.assertEqual(result["agreed"], 1)
        self.assertEqual(c.profile(c.by_id[70_200])["agreed"]["club"], "Öteki FK")

    def test_age_never_hides_or_devalues_today(self):
        old, young = player(70_300, "dl", 80, age=33, value=100_000, wage=900), player(70_301, "dl", 80, age=25, value=100_000, wage=900)
        c = career([old, young])
        ready = {r["id"]: r for r in scout.scout(c, {"mode": "hazir", "position": "dl"}, POUND)["rows"]}
        self.assertEqual(ready[old.id]["quality"], ready[young.id]["quality"])
        self.assertNotIn(old.id, {r["id"] for r in scout.scout(c, {"mode": "hazir", "position": "dl", "max_age": "30"}, POUND)["rows"]})
        deal = lambda years: {r["id"]: r["opportunity"] for r in scout.scout(c, {"mode": "firsat", "position": "dl", "years": years}, POUND)["rows"]}
        self.assertEqual(scoring.lasting(old, "dl", 1), 1)
        self.assertLess(scoring.lasting(old, "dl", 5), scoring.lasting(old, "dl", 2))
        self.assertLess(deal("5")[old.id], deal("5")[young.id])

    def test_elite_search(self):
        star, good = player(70_400, "dl", 84, value=900_000, wage=900), player(70_401, "dl", 58, value=1000, wage=10)
        c = career([star, good])
        result = scout.scout(c, {"mode": "elit", "position": "dl", "budget": "1000000"}, POUND)
        self.assertEqual(result["rows"][0]["id"], star.id)
        # Geçenler üstte, kalan yer en yakınlarla dolar: tek kişi geçti diye liste tek satıra düşmez.
        self.assertTrue(0 < result["passed"] < len(result["rows"]))
        self.assertTrue(all((r["quality"] >= result["floor"] - .1) == (i < result["passed"]) for i, r in enumerate(result["rows"])))
        self.assertIn("altında", result["rows"][-1]["reason"])
        near = scout.scout(c, {"mode": "elit", "position": "dl", "budget": "1000"}, POUND)
        self.assertEqual((near["passed"], near["rows"][0]["id"]), (0, good.id))
        self.assertFalse(scout.scout(c, {"mode": "elit", "position": "dl", "budget": "1000", "min_quality": "80"}, POUND)["rows"])

    def test_calibration_scenarios(self):
        def made(uid, role, inside, outside, ca, **changes):
            names = scoring.ROLES[role]["agirliklar"]
            return player(uid, "dl", 60, ca=ca, pa=ca, raw=bytes(inside if a in names else 60 if a == "consistency" else outside for a in ATTRIBUTES), **changes)
        fit, unfit = made(70_500, "savunmaci_bek", 85, 40, 110), made(70_501, "savunmaci_bek", 48, 90, 150)
        average, bargain = made(70_502, "savunmaci_bek", 58, 58, 112, value=100, wage=10), made(70_503, "savunmaci_bek", 84, 70, 160, value=800_000, wage=3000)
        c = career([fit, unfit, average, bargain])
        rows = scout.scout(c, {"mode": "firsat", "position": "dl", "role": "savunmaci_bek"}, POUND)["rows"]
        order = [r["id"] for r in rows]
        rate = lambda p: squad.rate(p, "dl", "savunmaci_bek")[2]
        self.assertGreater(rate(fit), rate(unfit))                # Düşük CA ama role çok uygun > yüksek CA ama uygunsuz
        self.assertEqual(order[0], bargain.id)                    # Mutlak kalitesi yüksek ve ucuz olan önde
        self.assertNotIn(average.id, order)                       # Çok ucuz ama vasat olan hiç girmez

    def test_low_reputation_league_and_unknown_league_are_scanned(self):
        c = career([player(70_600, "dc", 88, club=4), player(70_601, "dc", 87, club=5)])
        c.clubs[4], c.clubs[5] = {"name": "Küçük SK", "nation": 2, "reputation": 1500, "women": False}, {"name": "Ligsiz SK", "nation": 2, "reputation": None, "women": False}
        c.add_leagues({"leagues": {7: {"name": "Alt lig", "nation": 2, "top": "x", "reputation": 1000}}, "members": {4: 7}, "failed": False})
        rows = scout.scout(c, {"mode": "kalite", "position": "dc", "chance": "olasi"}, POUND)["rows"]
        self.assertEqual([r["id"] for r in rows[:2]], [70_600, 70_601])
        self.assertIsNone(rows[1]["league"])

    def test_rankings_are_separate(self):
        c = career([player(80_000, "stc", 72, free=True, club=None, value=0, wage=None, end=None), player(80_001, "stc", 45, age=18, pa=190),
                    player(80_002, "stc", 70, end=TODAY + timedelta(days=100))])
        rows = {mode: scout.scout(c, {"mode": mode}, POUND)["rows"] for mode in scout.MODES}
        self.assertEqual(rows["kalite"], sorted(rows["kalite"], key=lambda r: -r["quality"]))
        self.assertEqual([r["cost"] for r in rows["maliyet"]], sorted(r["cost"] for r in rows["maliyet"]))
        self.assertEqual(rows["potansiyel"][0]["id"], 80_001)
        self.assertTrue(all(r["age"] <= 21 for r in rows["genc"]))
        self.assertTrue(all(r["gain"] >= 1 for r in rows["hazir"]))
        self.assertGreater(max(r["age"] for r in rows["hazir"]), 30)
        self.assertEqual([r["id"] for r in rows["serbest"]], [80_000])
        self.assertEqual(rows["serbest"][0]["fee"], 0)
        self.assertEqual([r["id"] for r in rows["sozlesme"]], [80_002])

    def test_own_and_womens_players_are_excluded(self):
        c = career([player(90_000, "gk", 90, club=9), player(90_001, "gk", 90, club=2, loan=True, loan_from=1)])
        ids = {r["id"] for r in scout.scout(c, {"mode": "kalite", "position": "gk"}, POUND)["rows"]}
        self.assertFalse(ids & {90_000, 90_001, 100})

    def test_release_clause_lowers_the_known_fee(self):
        price = lambda clauses, ours=1, theirs=2, **changes: transfer.price(player(1, value=5_000_000, clauses=clauses, **changes), ours, theirs)
        self.assertEqual(price((("genel", 1_000_000),)), (1_000_000, "madde"))
        self.assertEqual(price((("genel", 9_000_000),)), (5_000_000, "deger"))
        self.assertEqual(price((("yurt_disi", 1_000_000),)), (1_000_000, "madde"))
        self.assertEqual(price((("yurt_disi", 1_000_000),), theirs=1), (5_000_000, "deger"))
        self.assertEqual(price((("yurt_ici", 1_000_000),)), (5_000_000, "deger"))
        self.assertEqual(price((("yurt_ici", 1_000_000),), theirs=1), (1_000_000, "madde"))
        for kind in ("kume_duserse", "yukselemezse", "ust_lig", "kosullu"):
            self.assertEqual(price(((kind, 1),)), (5_000_000, "deger"))
        self.assertEqual(price((("genel", 9_000_000),), doubt="sozlesme"), (9_000_000, "madde"))
        self.assertEqual(price((), doubt="yas"), (None, None))
        # Oyun değeri maddeyle sınırlar: değer, bize kapalı maddenin tutarıysa gerçek bedel bilinmez.
        self.assertEqual(price((("yurt_ici", 5_000_000),)), (None, "sinirli"))
        self.assertEqual(price((("yurt_ici", 5_000_000),), theirs=1), (5_000_000, "madde"))
        self.assertEqual(price((("kosullu", 5_010_000), ("genel", 8_000_000))), (8_000_000, "madde"))

    def test_value_capped_by_foreign_clause_is_not_a_bargain(self):
        p = player(70_700, "dc", 85, value=100_000, clauses=(("yurt_ici", 100_000),), club=3)
        c = career([p])
        c.clubs[3]["nation"] = 2
        result = scout.scout(c, {"mode": "firsat", "position": "dc", "budget": "2000000"}, POUND)
        self.assertNotIn(p.id, {r["id"] for r in result["rows"]})
        row = next(r for r in result["uncertain"] if r["id"] == p.id)
        self.assertEqual((row["doubt"], row["cost"]), ("madde", None))
        self.assertIn("madde", row["reason"])
        c.clubs[3]["nation"] = 1
        self.assertEqual(scout.scout(c, {"mode": "firsat", "position": "dc", "budget": "2000000"}, POUND)["rows"][0]["id"], p.id)

    def test_placeholder_club_reputation_is_unknown(self):
        from types import SimpleNamespace as S
        from core import reader
        self.assertEqual([reader.club_reputation(S(reputation=r)) for r in (None, 0, 1, 2, 6000)], [None, None, None, 2, 6000])

    def test_release_clause_reading(self):
        from types import SimpleNamespace as S
        from core import reader
        clause = lambda raw, parameter, value: S(kind=S(raw=raw), parameter=parameter, value=value)
        read = lambda *clauses, start=TODAY - timedelta(days=300): reader.release_clauses(S(clauses=clauses, start=start), TODAY)
        self.assertEqual(read(clause(0, None, 5), clause(16, None, 6), clause(1, None, 7), clause(32, None, 8), clause(0, None, None)), (("genel", 5), ("yurt_disi", 6), ("kume_duserse", 7)))
        self.assertEqual(read(clause(18, 400, 5), clause(18, 200, 4)), (("yurt_ici", 5),))
        self.assertEqual(read(clause(0, 400, 5)), (("kosullu", 5),))
        self.assertEqual(read(clause(18, 400, 5), start=None), ())

    def test_replacements(self):
        promising = player(91_000, "gk", 50, age=18, pa=195)
        c = career([promising])
        result = scout.replacements(c, {"id": "100"}, POUND)
        base = result["current"]
        self.assertTrue(result["ready"])
        self.assertTrue(all(r["quality"] >= base["quality"] + 1 and r["score"] > base["score"] and r["position"] == "gk" for r in result["ready"]))
        self.assertNotIn(promising.id, {r["id"] for r in result["ready"]})
        self.assertEqual(result["future"][0]["id"], promising.id)
        self.assertRaises(InputError, scout.replacements, c, {"id": "1001"}, POUND)


class Estimates(unittest.TestCase):
    def recent(self):
        roll, players = random.Random(5), []
        for i in range(600):
            level, club = roll.randint(45, 85), roll.choice((2, 3))
            players.append(player(200_000 + i, "mc", level, club=club, age=roll.randint(19, 35), reputation=level * 100, start=TODAY - timedelta(days=30), wage=round(2 ** (level / 6) * (4 if club == 3 else 1) * roll.uniform(.9, 1.1))))
        return players

    def test_wage_estimate_learns_from_new_contracts(self):
        c = career(self.recent(), managed=((2, "Piyasa SK"), (3, "Öteki FK")))
        p = player(1, "mc", 70, reputation=7000, wage=None)
        expected = 2 ** (70 / 6)
        c.select_club(2)
        poor = c.demand(p)
        c.select_club(3)                                          # Kulüp değişince eski tahmin kalmaz
        rich = c.demand(p)
        self.assertAlmostEqual(poor / expected, 1, delta=.25)
        self.assertAlmostEqual(rich / expected, 4, delta=1)
        self.assertEqual(c.wages.demand(player(2, "mc", 70, reputation=7000, wage=50), 2), poor)          # Eski, düşük sözleşme ölçü değildir
        self.assertTrue(poor < c.wages.demand(player(3, "mc", 70, reputation=7000, wage=poor * 5), 2) < poor * 5)
        self.assertEqual(c.wages.demand(player(4, "mc", 70, age=None, wage=77), 2), 77)                   # Hesaplanamazsa bugünkü maaş

    def test_too_few_contracts(self):
        c = career()
        self.assertIsNone(c.wages.weights)
        self.assertEqual((c.demand(player(1, wage=500)), c.demand(player(2, wage=None))), (500, None))

    def test_chance_has_no_single_cutoff(self):
        score = lambda p, theirs=6000, **more: transfer.chance(p, 5400, theirs, (5900, 5900), date=TODAY, **more)[0]
        famous = player(1, reputation=6700, age=33, end=TODAY + timedelta(days=100))
        self.assertGreater(score(famous, wage=5000, wage_reference=30_000, fee=0, budget=10**6), transfer.CHANCE["duzeyler"]["düşük"])
        self.assertLess(score(famous), score(player(1, reputation=5000)))
        self.assertLess(score(player(1, reputation=6300, age=24)), score(player(1, reputation=6300, age=34)))
        self.assertLess(score(famous, wage=90_000, wage_reference=30_000), score(famous, wage=10_000, wage_reference=30_000))
        self.assertLess(score(player(1, reputation=8800), theirs=8500), transfer.CHANCE["duzeyler"]["düşük"])
        self.assertIsNone(transfer.chance(player(1), None, 5000)[0])
        self.assertIsNone(career(managed=()).chance(player(1), 0, 0, None, None)[0])

    def test_filter_hides_and_counts(self):
        star = player(300_000, "dc", 90, club=3, reputation=9500)
        c = career([star])
        c.clubs[3]["reputation"] = 9000
        hidden, shown = (scout.scout(c, {"mode": "kalite", "position": "dc", "chance": chance}, POUND) for chance in ("olasi", ""))
        self.assertNotIn(star.id, {r["id"] for r in hidden["rows"]})
        self.assertEqual((hidden["hidden"], shown["hidden"], shown["rows"][0]["id"]), (1, 0, star.id))
        self.assertEqual(shown["rows"][0]["chance_level"], "çok düşük")


class MissingData(unittest.TestCase):
    def test_nothing_breaks_and_nothing_is_zero(self):
        holes = [player(400_000, "dl", 80, pa=None, age=20), player(400_001, "dl", 80, ca=0, pa=0), player(400_002, "dl", 80, age=None, born=None, end=None, doubt="sozlesme"),
                 player(400_003, "dl", 80, wage=None, value=None, start=None), player(400_004, "dl", 80, reputation=None, nations=(), club=777),
                 player(400_005, "dl", 80, raw=bytes(len(ATTRIBUTES)), shown=bytes(len(ATTRIBUTES)))]
        c = career(holes)
        own = [p for p in c.squad() if p.best[0] == "dl"][0]
        for mode in scout.MODES:
            scout.scout(c, {"mode": mode}, POUND)
            scout.scout(c, {"mode": mode, "position": "dl", "budget": "5000000", "max_wage": "9000", "chance": "olasi"}, POUND)
        own.pa = None
        scout.replacements(c, {"id": str(own.id)}, POUND)
        for p in holes:
            c.profile(p)
        for sort in SORTS:
            c.search({"sort": sort})
        quality = {r["id"]: r["quality"] for r in scout.scout(c, {"mode": "kalite", "position": "dl"}, POUND)["rows"]}
        self.assertGreaterEqual(quality[400_001], 79)             # CA okunamadı: sıfır sayılıp kaliteyi düşürmez
        self.assertNotIn(400_005, quality)
        self.assertIsNone(c.profile(holes[5])["attributes"]["pace"])

    def test_unreadable_attribute_is_not_a_difference(self):
        shown = bytes(0 if a in ("tackling", "pace") else 16 for a in ATTRIBUTES)
        c = career([player(400_010, "dl", 80, shown=shown)])
        own = [p for p in c.squad() if p.best[0] == "dl"][0]
        row = next(r for r in scout.replacements(c, {"id": str(own.id)}, POUND)["ready"] if r["id"] == 400_010)
        self.assertFalse({name for name, _ in row["better"] + row["worse"]} & {"tackling", "pace"})


class Cache(unittest.TestCase):
    def part(self):
        c = career([player(5, "dl", 70, name="Şık \ud800 \"x\"\nÇ", agreed=(3, TODAY), clauses=(("genel", 5),), age=None, born=None)])
        return c, {"date": c.date, "build": c.build, "managed": c.managed, "players": c.players, "clubs": c.clubs, "nations": c.nations,
                   "tactics": {1: [{"name": "T", "slots": [("gk", None)] * 11}]}, "finances": c.all_finances, "missing": [], "warnings": []}

    def test_round_trip(self):
        c, part = self.part()
        line = kayit.pack(part)
        self.assertEqual(line.count(b"\n"), 1)
        back = kayit.unpack(line)
        fields = lambda p: [getattr(p, k) if k != "clauses" else [list(x) for x in p.clauses] for k in Player.__slots__]
        self.assertEqual([fields(p) for p in back["players"]], [fields(p) for p in c.players])
        self.assertEqual({k: v for k, v in back.items() if k != "players"}, {k: v for k, v in part.items() if k != "players"})
        leagues = {"leagues": {4: {"name": "L"}}, "members": {1: 4}, "failed": False}
        self.assertEqual(kayit.unpack(kayit.pack(leagues)), leagues)

    def test_changed_or_broken_cache_is_ignored(self):
        good = b"anahtar\n" + kayit.pack(self.part()[1]) + kayit.pack({"leagues": {}, "members": {}, "failed": False})
        app.CACHE.parent.mkdir(parents=True, exist_ok=True)
        self.addCleanup(app.CACHE.unlink)
        app.CACHE.write_bytes(good)
        self.assertEqual(len(app.cached("anahtar")), 2)
        self.assertIsNone(app.cached("baska"))
        for bad in (b"", b"anahtar\n", good[:-40], good[:len(good) // 2], b"anahtar\n[]\n[]\n", b"anahtar\n{}\n{}\n", b'anahtar\n{"players":[[1]],"date":1,"finances":[],"tactics":[]}\n{"members":[]}\n'):
            app.CACHE.write_bytes(bad)
            self.assertIsNone(app.cached("anahtar"))

    def test_cache_cannot_run_code(self):
        mark = Path(TEMP.name) / "calisti"

        class Trap:
            def __reduce__(self):
                return Path.touch, (mark,)
        app.CACHE.parent.mkdir(parents=True, exist_ok=True)
        self.addCleanup(app.CACHE.unlink)
        for data in (pickle.dumps(Trap()), b"anahtar\n" + pickle.dumps(Trap()), pickle.dumps("anahtar") + pickle.dumps(Trap())):
            app.CACHE.write_bytes(data)
            self.assertIsNone(app.cached("anahtar"))
        self.assertFalse(mark.exists())
        self.assertFalse([f.name for f in (ROOT / "app.py", *(ROOT / "core").glob("*.py")) if "import pickle" in f.read_text(encoding="utf-8")])

    def test_key_follows_the_save(self):
        save = Path(TEMP.name) / "a.fm"
        save.write_bytes(b"1")
        first = app.cache_key(save)
        self.assertEqual(first, app.cache_key(save))
        save.write_bytes(b"12")
        self.assertNotEqual(first, app.cache_key(save))
        save.write_bytes(b"21")
        os.utime(save, ns=(1, 1))
        self.assertNotIn(app.cache_key(save), (first,))


class Page(unittest.TestCase):
    def test_money_fields_accept_thousands_separators(self):
        # type="number" kutusu 5.000.000 yazısını 5 okur.
        fields = [tag for tag in (ROOT / "index.html").read_text(encoding="utf-8").split("<") if "data-money" in tag]
        self.assertEqual(len(fields), 8)
        self.assertFalse([tag for tag in fields if "type=" in tag])


class Squad(unittest.TestCase):
    def test_assignment_is_optimal(self):
        from itertools import permutations
        roll = random.Random(3)
        for _ in range(50):
            costs = [[roll.random() for _ in range(6)] for _ in range(4)]
            best = min(sum(costs[i][j] for i, j in enumerate(order)) for order in permutations(range(6), 4))
            self.assertAlmostEqual(sum(costs[i][j] for i, j in squad.assign(costs).items()), best)

    def test_analysis(self):
        c = career()
        a = squad.analyse(c)
        self.assertAlmostEqual(a["average"], 60, delta=.5)
        self.assertTrue(all(s["gap"] == 8 for s in a["slots"]))
        self.assertEqual(len({s["first"]["id"] for s in a["slots"]} | {s["second"]["id"] for s in a["slots"]}), 22)

    def test_missing_position_comes_first(self):
        c = career()
        c.players[:] = [p for p in c.players if p.club != 1 or p.best[0] != "dl"]
        a = squad.analyse(c)
        self.assertEqual(a["priorities"][0]["position"], "dl")
        self.assertIsNone(next(s for s in a["slots"] if s["position"] == "dl")["first"])

    def test_tiny_and_empty_squads(self):
        c = career()
        c.players[:] = [p for p in c.players if p.club != 1]
        self.assertIsNone(squad.analyse(c)["average"])
        self.assertTrue(scout.scout(c, {}, POUND)["rows"])

    def test_plan_is_checked(self):
        c = career()
        self.assertEqual(squad.check_plan(c, {"formation": "4-4-2"}), {"formation": "4-4-2"})
        for bad in ({"formation": "9-9-9"}, {"formation": "4-4-2", "roles": ["kanat"] * 11}, {"formation": "4-4-2", "roles": "x"}):
            self.assertRaises(InputError, squad.check_plan, c, bad)


class Search(unittest.TestCase):
    def setUp(self):
        self.c = career([player(5, "dl", 70, name="Çağlar ŞIKOĞLU", nations=(2, 1), left=20, right=18, age=None, wage=None, value=None, end=None),
                         player(6, "stc", 70, free=True, club=None, value=0, wage=None, end=None), player(7, "stc", 71, loan=True)])

    def ids(self, **args):
        return [p.id for p in self.c.find(args)]

    def test_filters(self):
        for args, test in (
                ({"min_age": "20", "max_age": "23"}, lambda p: p.age is not None and 20 <= p.age <= 23), ({"min_ca": "130", "max_ca": "150"}, lambda p: 130 <= p.ca <= 150),
                ({"min_pa": "150"}, lambda p: p.pa >= 150), ({"min_value": "1000", "max_value": "90000"}, lambda p: p.value is not None and 1000 <= p.value <= 90000),
                ({"max_wage": "400"}, lambda p: p.wage is not None and p.wage <= 400), ({"nation": "2"}, lambda p: 2 in p.nations), ({"status": "free"}, lambda p: p.free),
                ({"status": "loan"}, lambda p: p.loan), ({"foot": "left"}, lambda p: p.foot in ("left", "both")), ({"foot": "both"}, lambda p: p.foot == "both"),
                ({"ends": "48"}, lambda p: p.end is not None), ({"club": "bizim"}, lambda p: p.club == 1), ({"position": "dl"}, lambda p: p.rating("dl") >= 15),
                ({"attributes": "pace:14,passing:13"}, lambda p: p.shown[0] >= 14), ({"position": "stc", "min_ca": "140", "max_wage": "5000"}, lambda p: p.rating("stc") >= 15 and p.ca >= 140 and p.wage is not None and p.wage <= 5000)):
            with self.subTest(args):
                self.assertEqual(set(self.ids(**args)), {p.id for p in self.c.players if test(p)})

    def test_turkish_letters(self):
        for text in ("caglar", "ÇAĞLAR", "şıkoğlu", "SIKOGLU"):
            self.assertIn(5, self.ids(q=text))

    def test_sorting_keeps_unknown_last(self):
        for sort, value in SORTS.items():
            for direction in ("asc", "desc"):
                found = [value(self.c.by_id[i]) for i in self.ids(sort=sort, dir=direction)]
                known = [v for v in found if v is not None]
                self.assertEqual(known, sorted(known, reverse=direction == "desc"))
                self.assertEqual(found[:len(known)], known)

    def test_paging(self):
        seen = [r["id"] for page in range(self.c.search({})["total"] // 60 + 1) for r in self.c.search({"page": str(page)})["rows"]]
        self.assertEqual(sorted(seen), sorted(p.id for p in self.c.players))
        self.assertTrue(self.c.search({"page": "9999"})["rows"])

    def test_league_filter_waits_for_second_part(self):
        self.assertEqual(self.ids(league="4"), [])
        self.c.add_leagues({"leagues": {4: {"name": "Lig", "nation": 1, "top": "Bizim FK", "reputation": 1}}, "members": {1: 4}, "failed": False})
        self.assertEqual(len(self.ids(league="4")), 22)

    def test_bad_input(self):
        for args in ({"min_age": "x"}, {"min_age": "-1"}, {"min_age": "30", "max_age": "20"}, {"position": "xx"}, {"sort": "__class__"}, {"attributes": "yok:3"}, {"attributes": "pace:99"},
                     {"role": "kanat"}, {"position": "gk", "role": "kanat"}, {"status": "x"}, {"foot": "x"}, {"ends": "9" * 30}, {"page": "x"}, {"country": "1e9"}):
            with self.subTest(args):
                self.assertRaises(InputError, self.c.search, args)


class Money(unittest.TestCase):
    def test_total_cost_uses_weekly_wage(self):
        c = career([player(1, "dc", 80, value=1_000_000, wage=10_000), player(2, "dc", 80, value=None)])
        rows = {r["id"]: r for r in scout.scout(c, {"mode": "kalite", "position": "dc", "years": "3"}, POUND)["rows"]}
        self.assertEqual((rows[1]["cost"], rows[2]["cost"]), (1_000_000 + 10_000 * 52 * 3, None))

    def test_text(self):
        euro = {"currency": "EUR", "rate": 1.2}
        self.assertEqual([scout.money_text(n, POUND) for n in (950, 65_075, 1_250_000)], ["£950", "£65 bin", "£1,2 mn"])
        self.assertEqual(scout.money_text(1_000_000, euro), "€1,2 mn")

    def test_budget_is_never_invented(self):
        c = career()
        c.all_finances = []
        self.assertIsNone(c.budget())


class Lists(unittest.TestCase):
    def setUp(self):
        for file in (store.FOLDER / "kariyerler").glob("*"):
            file.unlink()

    def test_add_note_priority_and_changes(self):
        s = store.Store(career())
        s.change({"action": "new-list", "name": "Bekler"})
        other = s.lists()["lists"][1]["id"]
        s.change({"action": "add", "id": 1001, "list": "ana"})
        self.assertRaises(InputError, s.change, {"action": "add", "id": 1001, "list": "ana"})
        key = s.change({"action": "add", "id": 1001, "list": other})["items"][0]["key"]
        s.change({"action": "update", "key": key, "note": "izle", "priority": 1})

        later = career(today=TODAY + timedelta(days=90))
        p = later.by_id[1001]
        p.ca, p.value = p.ca + 4, p.value + 1000
        item = next(i for i in store.Store(later).lists()["items"] if i["key"] == key)
        self.assertEqual((item["note"], item["priority"], item["since_last"]["ca"], item["since_last"]["value"], item["since_last"]["wage"]), ("izle", 1, 4, 1000, 0))
        later_again = store.Store(career(today=TODAY + timedelta(days=90)))
        self.assertEqual(len(later_again.data["items"][0]["history"]), 2)

    def test_careers_stay_apart(self):
        store.Store(career()).change({"action": "add", "id": 1001, "list": "ana"})
        self.assertEqual(store.Store(career(seed=2)).lists()["items"], [])              # Aynı menajer, başka kariyer
        self.assertEqual(store.Store(career(manager="Başka HOCA")).lists()["items"], [])
        self.assertEqual(len(store.Store(career()).lists()["items"]), 1)

    def test_reused_number_is_not_matched(self):
        s = store.Store(career())
        s.change({"action": "add", "id": 1001, "list": "ana"})
        c = career()
        c.by_id[1001].born = date(1980, 1, 1)
        self.assertIsNone(store.Store(c).lists()["items"][0]["player"])

    def test_club_and_plan_are_remembered(self):
        clubs = ((1, "Bizim FK"), (3, "Öteki FK"))
        s = store.Store(career(managed=clubs))
        s.select_club(1)
        s.set_plan({"formation": "4-4-2"})
        c = career(managed=clubs)
        store.Store(c)
        self.assertEqual((c.club_id, c.plan), (1, {"formation": "4-4-2"}))

    def test_broken_file_is_kept_aside(self):
        s = store.Store(career())
        s.save()
        s.path.write_text("{bozuk", encoding="utf-8")
        self.assertEqual(store.Store(career()).lists()["items"], [])
        self.assertTrue(s.path.with_suffix(".bozuk").exists())

    def test_bad_input(self):
        s = store.Store(career())
        for body in ({}, {"action": "add", "id": 1, "list": "ana"}, {"action": "add", "id": 1001, "list": "x"}, {"action": "remove", "key": "x"}, {"action": "new-list", "name": " "}, {"action": "delete-list", "list": "ana"}):
            self.assertRaises(InputError, s.change, body)


class Export(unittest.TestCase):
    def test_every_kind(self):
        c = career([player(5, "dl", 70, name="=1+1;\"x\"", value=None)])
        s = store.Store(c)
        s.change({"action": "add", "id": 5, "list": "ana"})
        info = export.metadata(c, POUND)
        for kind, args in (("squad", {}), ("players", {"q": "=1"}), ("scout", {"position": "dl"}), ("lists", {}), ("compare", {"ids": "5,1001"}), ("finance", {})):
            with self.subTest(kind):
                rows = export.build(c, s, POUND, kind, args)
                data = json.loads(export.render(rows, info, "json"))
                self.assertEqual((len(data["kayitlar"]), data["bilgi"]["Kariyer kulübü"], data["bilgi"]["Oyun sürümü"]), (len(rows), "Bizim FK", "FM26 26.0.0"))
                raw = export.render(rows, info, "csv")
                self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
                table = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";"))
                self.assertEqual(len(table), len(rows))
                self.assertEqual(table[0]["Kariyer tarihi"], str(TODAY))
                self.assertNotIn(TEMP.name, raw.decode("utf-8-sig"))
        table = list(csv.DictReader(io.StringIO(export.render(export.build(c, s, POUND, "players", {"q": "=1"}), info, "csv").decode("utf-8-sig")), delimiter=";"))
        self.assertEqual((table[0]["Oyuncu"], table[0]["Piyasa değeri"]), ("'=1+1;\"x\"", ""))

    def test_currency(self):
        c = career()
        row = export.build(c, None, {"currency": "EUR", "rate": 2}, "squad", {})[0]
        self.assertEqual(row["Maaş / hafta"], c.squad()[0].wage * 2)


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        app.CAREER = career(managed=((1, "Bizim FK"), (3, "Öteki FK")))
        app.CAREER.add_leagues({"leagues": {}, "members": {}, "failed": False})
        app.STORE = store.Store(app.CAREER)
        app.STATE.update(status="ready", load=1)

    @classmethod
    def tearDownClass(cls):
        app.stop_reader()
        cls.server.shutdown()
        cls.server.server_close()

    def ask(self, path, body=None, cookie=True, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        if cookie:
            headers["Cookie"] = f"fm={app.TOKEN}"
        if body is not None:
            headers.setdefault("Content-Type", "application/json")
        connection.request("GET" if body is None else "POST", path, body if body is None or isinstance(body, (str, bytes)) else json.dumps(body), headers)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, json.loads(data) if response.headers["Content-Type"].startswith("application/json") else data, response

    def wait(self):
        for _ in range(400):
            if app.STATE["status"] != "loading":
                return self.ask("/api/state")[1]
            time.sleep(.1)
        self.fail("Kayıt okuma bitmedi.")

    def test_only_own_window_is_allowed(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertEqual(self.ask("/api/state")[0], 200)
        for status, *_ in (self.ask("/api/state", cookie=False), self.ask("/", cookie=False), self.ask("/api/state", Host="kotu.example"), self.ask("/api/state", Origin="https://kotu.example"),
                           self.ask("/api/state", cookie=False, Cookie="fm=yanlis"), self.ask("/api/load", {"path": "x"}, Origin="https://kotu.example"), self.ask("/?anahtar=yanlis", cookie=False)):
            self.assertEqual(status, 403)
        status, _, response = self.ask(f"/?anahtar={app.TOKEN}", cookie=False)
        self.assertEqual((status, response.headers["Location"]), (303, "/"))
        self.assertIn("HttpOnly; SameSite=Strict", response.headers["Set-Cookie"])

    def test_bad_requests(self):
        for path in ("/../app.py", "/%2e%2e/app.py", "/vendor/fmsave/_version.py", "/api/yok"):
            self.assertEqual(self.ask(path)[0], 404)
        for path in ("/api/player?id=x", "/api/player?id=1", "/api/players?min_age=abc", "/api/players?sort=x", "/api/scout?mode=x", "/api/compare?ids=", "/api/compare?ids=1,2,3,4,5,6", "/api/replacements?id=1001"):
            status, data, _ = self.ask(path)
            self.assertEqual((path, status), (path, 400))
            self.assertTrue(data["error"])
        for body, headers in (("{", {}), ("[]", {}), ("", {}), ("x" * 20000, {}), ("{}", {"Content-Type": "text/plain"})):
            self.assertEqual(self.ask("/api/lists", body, **headers)[0], 400)
        self.assertEqual(self.ask("/api/settings", {"currency": "EUR", "rate": "1"})[0], 400)
        self.assertEqual(self.ask("/api/club", {"id": 2})[0], 400)

    def test_choosing_a_club(self):
        state = self.ask("/api/club", {"id": 3})[1]
        self.assertEqual((state["club"]["name"], state["budget"]["transfer"]), ("Öteki FK", 3_000_000))
        self.assertEqual(len(self.ask("/api/club", {"id": 1})[1]["squad"]), 22)
        self.assertEqual(self.ask("/api/plan", {"formation": "4-4-2"})[1]["formation"], "4-4-2")

    def test_broken_saves_keep_the_open_career(self):
        folder = Path(TEMP.name)
        (folder / "bos.fm").write_bytes(b"")
        (folder / "cop.fm").write_bytes(random.Random(1).randbytes(300_000))
        files = ["bos.fm", "cop.fm"]
        if REAL:
            with open(REAL, "rb") as source:
                (folder / "yarim.fm").write_bytes(source.read(8_000_000))
            files.append("yarim.fm")
        for name in files:
            with self.subTest(name):
                self.assertEqual(self.ask("/api/load", {"path": str(folder / name)})[0], 200)
                state = self.wait()
                self.assertEqual((state["status"], state["players"]), ("ready", len(app.CAREER.players)))
                self.assertIn("Önceki kariyer açık kaldı", state["notice"])
        for path in ("", "yok.fm", str(ROOT / "app.py")):
            self.assertEqual(self.ask("/api/load", {"path": path})[0], 400)


@unittest.skipUnless(REAL, "FM_KAYIT tanımlı değil")
class RealSave(unittest.TestCase):
    """Gerçek FM26 kaydı: okuyucunun kendisiyle karşılaştırma."""

    @classmethod
    def setUpClass(cls):
        warnings.simplefilter("ignore")
        app.stop_reader()
        app.CAREER, app.STATE["status"], app.STATE["load"] = None, "empty", 0
        app.begin_load(REAL)
        while app.STATE["status"] == "loading" or not app.CAREER.leagues_ready:
            time.sleep(.1)
        cls.c = app.CAREER

    def test_values_match_the_reader(self):
        from core import reader
        with reader.fmsave.open(REAL, strict=True) as save:
            source = {p.uid: p for p in save.players()}
            self.assertEqual(save.info.game_date, self.c.date)
        self.assertEqual(set(source), set(self.c.by_id))
        for p in self.c.players:
            s = source[p.id]
            self.assertEqual((p.name, p.age, p.ca, p.pa, p.club), (s.name or "İsim okunamadı", s.age, s.ability.current, s.ability.potential, s.club_uid))
            self.assertEqual(list(p.shown), [getattr(s.attributes, a) for a in ATTRIBUTES])
            self.assertEqual(list(p.positions), [getattr(s.positions, a) for a in POSITIONS])
            if not p.free:
                self.assertEqual((p.value, p.wage), (s.transfer_value, (s.contract.wage or None) if s.contract else None))

    def test_cache_gives_the_same_career(self):
        first = [[getattr(p, k) for k in Player.__slots__ if k != "clauses"] for p in self.c.players]
        if app.READER:
            app.READER.wait()                                     # Önbellek dosyası okuyucu kapanırken tamamlanır.
        start = time.perf_counter()
        app.begin_load(REAL)
        while app.STATE["status"] == "loading" or not app.CAREER.leagues_ready:
            time.sleep(.01)
        self.assertLess(time.perf_counter() - start, 5)
        self.assertEqual(first, [[getattr(p, k) for k in Player.__slots__ if k != "clauses"] for p in app.CAREER.players])

    def test_bargains_are_good_players(self):
        for position in POSITIONS:
            result = scout.scout(self.c, {"mode": "firsat", "position": position}, POUND)
            for row in result["rows"][:20]:
                self.assertGreaterEqual(row["quality"], result["floor"])

    def test_speed(self):
        for args in ({}, {"q": "a"}, {"sort": "name"}, {"position": "mc", "sort": "score"}):
            start = time.perf_counter()
            self.c.search(args)
            self.assertLess(time.perf_counter() - start, .5)


if __name__ == "__main__":
    unittest.main()
