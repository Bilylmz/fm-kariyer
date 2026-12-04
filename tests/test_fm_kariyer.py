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
from core import export, scoring, scout, squad, store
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
        raw=bytes([level] * len(ATTRIBUTES)), shown=bytes([max(1, round(level / 5))] * len(ATTRIBUTES)), left=5, right=20, value=round(price), wage=round(price / 500), end=date(2031, 6, 30), release=None)
    values.update(changes)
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
        self.assertEqual(scoring.quality(a, a.best[2]), scoring.quality(b, b.best[2]))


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
        c = career([player(70_000, "dc", 80, value=None, wage=100), player(70_001, "dc", 80, value=1000, wage=None)])
        result = scout.scout(c, {"mode": "kalite", "budget": "2000000", "max_wage": "5000"}, POUND)
        self.assertTrue(result["rows"])
        self.assertTrue(all(r["fee"] <= 2_000_000 and r["wage"] <= 5000 for r in result["rows"]))
        self.assertEqual(result["unknown"], 2)
        unlimited = {r["id"]: r for r in scout.scout(c, {"mode": "kalite", "position": "dc"}, POUND)["rows"]}
        self.assertIsNone(unlimited[70_000]["opportunity"])
        self.assertIsNone(unlimited[70_001]["cost"])

    def test_rankings_are_separate(self):
        c = career([player(80_000, "stc", 72, free=True, club=None, value=0, wage=None, end=None), player(80_001, "stc", 45, age=18, pa=190),
                    player(80_002, "stc", 70, end=TODAY + timedelta(days=100))])
        rows = {mode: scout.scout(c, {"mode": mode}, POUND)["rows"] for mode in scout.MODES}
        self.assertEqual(rows["kalite"], sorted(rows["kalite"], key=lambda r: -r["quality"]))
        self.assertEqual([r["cost"] for r in rows["maliyet"]], sorted(r["cost"] for r in rows["maliyet"]))
        self.assertEqual(rows["potansiyel"][0]["id"], 80_001)
        self.assertTrue(all(r["age"] <= 21 for r in rows["genc"]))
        self.assertTrue(all(r["age"] <= (34 if r["position"] == "gk" else 30) and r["gain"] >= 1 for r in rows["hazir"]))
        self.assertEqual([r["id"] for r in rows["serbest"]], [80_000])
        self.assertTrue(rows["serbest"][0]["cost_estimated"])
        self.assertEqual([r["id"] for r in rows["sozlesme"]], [80_002])

    def test_own_and_womens_players_are_excluded(self):
        c = career([player(90_000, "gk", 90, club=9), player(90_001, "gk", 90, club=2, loan=True, loan_from=1)])
        ids = {r["id"] for r in scout.scout(c, {"mode": "kalite", "position": "gk"}, POUND)["rows"]}
        self.assertFalse(ids & {90_000, 90_001, 100})

    def test_release_clause_lowers_the_known_fee(self):
        self.assertEqual(player(1, value=5_000_000, release=1_000_000).fee, 1_000_000)
        self.assertEqual(player(1, value=5_000_000, release=9_000_000).fee, 5_000_000)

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
        self.assertEqual(a["average"], 60)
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
        self.assertEqual(scoring.total_cost(player(1, value=1_000_000, wage=10_000), 3, None), (1_000_000 + 10_000 * 52 * 3, False))
        self.assertEqual(scoring.total_cost(player(1, value=None), 3, 5), (None, False))
        self.assertEqual(scoring.total_cost(player(1, free=True, value=0, wage=None), 2, 100), (10_400, True))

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
        first = [(p.id, p.ca, p.value, p.best) for p in self.c.players]
        start = time.perf_counter()
        app.begin_load(REAL)
        while app.STATE["status"] == "loading" or not app.CAREER.leagues_ready:
            time.sleep(.01)
        self.assertLess(time.perf_counter() - start, 5)
        self.assertEqual(first, [(p.id, p.ca, p.value, p.best) for p in app.CAREER.players])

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
