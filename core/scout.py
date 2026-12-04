"""Akıllı Scout: dokuz ayrı sıralama ve bir oyuncunun yerine alınabilecekler. Mantık: docs/PUANLAMA.md

Her sonuç iki ayrı listedir: bedeli kayıttan doğrulanabilenler ve doğrulanamayanlar. İkinciler hiçbir zaman bütçeye uygun sayılmaz.
"""

from core import scoring, squad, transfer
from core.career import PAGE, InputError, choice, number, rounded
from core.model import ATTRIBUTES, POSITIONS

LIMITS = scoring.LIMITS
MODES = {
    "firsat": "En iyi fiyat/performans", "elit": "Elit fırsatlar", "kalite": "En kaliteli", "hazir": "En iyi hazır transfer", "maliyet": "En düşük toplam maliyet",
    "potansiyel": "En yüksek potansiyel", "genc": "En iyi genç yetenek", "serbest": "En iyi serbest oyuncu", "sozlesme": "Sözleşmesi yakında biten"}
# Bu sıralamalarda kadrodan iyi olma koşulu yoktur.
WITHOUT_FLOOR = ("potansiyel", "genc", "serbest")
# Bu sıralamalar bedelsiz kurulamaz; bedeli bilinmeyenler bütçe yazılmasa da ayrı listeye gider.
NEED_PRICE = ("firsat", "maliyet", "sozlesme")
FILTERS = ("country", "league", "nation", "club", "min_age", "max_age", "foot", "status", "min_ca", "min_pa", "ends")
# Gelme olasılığı süzgeci: gösterilecek en düşük puan. "olasi" yalnız çok düşükleri, "yuksek" ortanın altındakileri gizler.
CHANCES = {"olasi": transfer.CHANCE["duzeyler"]["düşük"], "yuksek": transfer.CHANCE["duzeyler"]["orta"]}
UNCERTAIN_SHOWN = 20
ELITE = "Üst düzey kulüp seviyesini"


def money_text(amount, settings):
    """1234567 → '£1,2 mn'. Kayıttaki tutar sterlindir."""
    euro = settings["currency"] == "EUR"
    value, sign = (amount * settings["rate"], "€") if euro else (amount, "£")
    if value >= 999_500:
        return f"{sign}{value / 1e6:.1f} mn".replace(".", ",")
    return f"{sign}{value / 1000:.0f} bin" if value >= 10_000 else f"{sign}{value:,.0f}".replace(",", ".")


class Search:
    """Bir scout aramasının sınırları ve adayların bunlara göre bedeli, maaşı ve gelme olasılığı."""

    def __init__(self, career, args, position, need_price):
        self.career, self.position = career, position
        self.budget, self.max_wage = number(args, "budget"), number(args, "max_wage")
        self.fee_share, self.wage_share = (1 + (number(args, key, 0, 500) or 0) / 100 for key in ("fee_extra", "wage_extra"))
        self.years = number(args, "years", 1, 6) or 3
        self.need_price = need_price or self.budget is not None
        self.least = CHANCES.get(choice(args, "chance", CHANCES))
        self.tests = career.filters({k: args[k] for k in FILTERS if args.get(k)})
        self.reference, money = career.wage_reference(), career.budget()
        self.purse = self.budget if self.budget is not None else money and money["transfer"]
        self.hidden = self.agreed = 0

    def terms(self, p):
        fee, basis = self.career.price(p)
        fee = None if fee is None else round(fee * self.fee_share)
        wage = self.career.demand(p)
        wage = None if wage is None else round(wage * self.wage_share)
        score, level, _ = self.career.chance(p, fee, wage, self.reference, self.purse)
        return {"fee": fee, "basis": basis, "demand": wage, "cost": None if fee is None or wage is None else fee + wage * 52 * self.years,
                "chance_score": score, "chance_level": level}

    def candidates(self, rate):
        """(oyuncu, rate sonucu, koşullar, bedeli doğrulandı mı). `rate` None verirse oyuncu elenir; maaş ve olasılık yalnız kalanlar için hesaplanır."""
        career, index = self.career, POSITIONS.index(self.position) if self.position else None
        for p in career.men:
            if not p.best or (career.club_id is not None and career.club_id in (p.club, p.loan_from)):
                continue
            if index is not None and p.positions[index] < LIMITS["en_az_mevki_notu"] or not all(test(p) for test in self.tests):
                continue
            fee = career.price(p)[0]
            if self.budget is not None and fee is not None and fee * self.fee_share > self.budget:
                continue
            rated = rate(p)
            if rated is None:
                continue
            terms = self.terms(p)
            fee, wage = terms["fee"], terms["demand"]
            if self.max_wage is not None and wage is not None and wage > self.max_wage:
                continue
            yield p, rated, terms, not (self.need_price and fee is None or self.max_wage is not None and wage is None)

    def reachable(self, p, terms):
        """Kaliteyi geçen adaylarda son eleme; gizlenenlerin sayısı kullanıcıya söylenir."""
        if p.agreed:
            self.agreed += 1
            return False
        if self.least is not None and terms["chance_score"] is not None and terms["chance_score"] < self.least:
            self.hidden += 1
            return False
        return True


def floors(career, args, position, role, mode):
    """(mevkiye göre istenen en düşük kalite, otomatik mi). Kullanıcı yazmadıysa kadronun o mevkideki, elit aramada üst düzey kulüplerin seviyesi."""
    chosen = number(args, "min_quality", 0, 100)
    if chosen is not None:
        return lambda code: chosen, False
    if mode == "elit":
        return lambda code: career.elite(), True
    eleven = squad.best_eleven(career)
    cache = {}

    def floor(code):
        if code not in cache:
            own = squad.level(career, code, role if code == position else None, eleven)
            # Kulüp yoksa dünya genelinde iyi sayılan bir taban: tavanın dörtte üçü.
            cache[code] = career.market.ceiling * .75 if own is None else own
        return cache[code]
    return floor, True


def details(search, p, position, rated, least, measure, terms):
    role, score, q = rated
    career = search.career
    return {"position": position, "role": role, "score": score, "quality": q, "floor": least, "measure": measure, **terms,
            "chance": career.market.opportunity(p, position, q, least, career.date, terms["fee"], terms["demand"], search.years),
            "left": scoring.months_left(p, career.date)}


def suits(mode, p, career):
    """Oyuncu bu sıralamaya girebilir mi? Yalnız kendi kaydına bakar; pahalı hesaplardan önce eler."""
    if mode == "serbest":
        return p.free
    if mode == "sozlesme":
        left = scoring.months_left(p, career.date)
        return left is not None and left <= LIMITS["sozlesme_ay"]
    if mode in ("potansiyel", "genc"):
        return p.age is not None and bool(p.pa) and p.age <= LIMITS["genc_yas" if mode == "genc" else "potansiyel_yas"]
    return True


def rank_value(mode, p, info, career, known=True):
    """Sıralama değeri (büyük olan üstte); oyuncu bu sıralamaya girmiyorsa None. Bedeli bilinmeyenler fiyat yerine kaliteyle sıralanır."""
    q, young = info["quality"], LIMITS["genc_paylari"]
    if mode == "hazir" and q < info["floor"] + 1:
        return None
    if mode == "potansiyel":
        return p.pa + q / 1000
    if mode == "genc":
        return 100 * (young["potansiyel"] * scoring.percent(p.pa, 100, 180) + young["kalite"] * scoring.percent(q, 40, career.market.ceiling)
                      + young["ucuzluk"] * (info["chance"]["cheap"] or 0))
    if not known or mode in ("kalite", "hazir", "elit", "serbest"):
        return q
    if mode == "maliyet":
        return None if info["cost"] is None else -info["cost"]
    return info["chance"]["score"]


def in_order(rows):
    return sorted(rows, key=lambda x: (-x[0], -x[1].ca, x[1].id))


def ranking(career, args):
    """(başlık ve sayılar, bedeli doğrulananlar, doğrulanamayanlar)"""
    mode = choice(args, "mode", MODES) or "firsat"
    position, role = career.position_role(args)
    floor, automatic = floors(career, args, position, role, mode)
    measure = ELITE if automatic and mode == "elit" else "İstenen seviyeyi" if not automatic or career.club_id is None else "Kadro seviyeni"
    free_floor = automatic and mode in WITHOUT_FLOOR
    search = Search(career, args, position, mode in NEED_PRICE)

    def find(below):
        """İstenen kalitenin en çok `below` puan altındakiler."""
        def rate(p):
            if not suits(mode, p, career):
                return None
            rated = squad.rate(p, position, role) if position else (p.best[1], p.best[2], scoring.quality(p, p.best[0], p.best[2]))
            return rated if rated[2] is not None and (below >= 100 or rated[2] >= floor(position or p.best[0]) - below) else None
        lists = {True: [], False: []}
        for p, rated, terms, known in search.candidates(rate):
            code = position or p.best[0]
            info = details(search, p, code, rated, floor(code), measure, terms)
            value = rank_value(mode, p, info, career, known)
            if value is not None and search.reachable(p, terms):
                lists[known].append((value, p, info))
        return in_order(lists[True]), in_order(lists[False])

    known, uncertain = find(100 if free_floor else 0)
    hidden, agreed = search.hidden, search.agreed
    # Elit seviyeyi küçük bütçeyle çok az oyuncu geçer; liste hemen altındakilerle tamamlanır. Geçenler kalite sırası gereği hep üsttedir.
    passed = len(known)
    if mode == "elit" and automatic and passed < PAGE:
        shown = max(len(uncertain), UNCERTAIN_SHOWN)
        for below in (5, 10, 100):
            known, uncertain = find(below)
            if len(known) >= PAGE:
                break
        known, uncertain = known[:PAGE], uncertain[:shown]
    return {"mode": mode, "title": MODES[mode], "floor": rounded(floor(position)) if position or mode == "elit" else None, "automatic": automatic and not free_floor,
            "passed": passed, "hidden": hidden, "agreed": agreed}, known, uncertain


def scout(career, args, settings):
    info, rows, uncertain = ranking(career, args)
    page = min(number(args, "page", 0, 10**6) or 0, max(0, (len(rows) - 1) // PAGE))
    return {**info, "total": len(rows), "page": page, "size": PAGE, "rows": [entry(career, p, i, settings) for _, p, i in rows[page * PAGE:(page + 1) * PAGE]],
            "uncertain_total": len(uncertain), "uncertain": [entry(career, p, i, settings) for _, p, i in uncertain[:UNCERTAIN_SHOWN]]}


def entry(career, p, info, settings):
    chance = info["chance"]
    return {**career.row(p, info["position"], info["role"]), "fee": info["fee"], "demand": info["demand"], "opportunity": rounded(chance["score"]),
            "expected_value": chance["expected_value"], "expected_wage": chance["expected_wage"], "cost": info["cost"], "gain": rounded(info["quality"] - info["floor"]),
            "chance": rounded(info["chance_score"]), "chance_level": info["chance_level"], "reason": reason(p, info, settings)}


DOUBTS = {"yas": "Oyun bu oyuncuya değer yazmamış; 31 yaş üstü uzun sözleşmelilerde böyle olur, bedelsiz demek değildir.",
          "yok": "Piyasa değeri kayıttan okunamadı.", "sozlesme": "Sözleşme bitişi okunamadığı için kayıttaki düşük değer doğrulanamıyor.",
          "madde": "Değeri, kulübüne açık olmayan bir serbest kalma maddesiyle sınırlı; isteyecekleri bedel daha yüksek olabilir."}


def reason(p, info, settings):
    """Puanı oluşturan ölçülerden kısa açıklama; her cümle hesaplanan bir değere dayanır."""
    text, chance, gain = [], info["chance"], info["quality"] - info["floor"]
    if gain >= .5:
        text.append(f"{info['measure']} {squad.comma(gain)} puan aşıyor.")
    elif info["measure"] == ELITE and gain <= -.05:
        text.append(f"Üst düzey kulüp seviyesinin {squad.comma(-gain)} puan altında.")
    if p.free:
        text.append("Bonservis bedeli yok.")
    elif info["fee"] is None:
        text.append(DOUBTS[p.doubt or "madde"])
    elif chance["expected_value"]:
        name, ratio = "Serbest kalma maddesi" if info["basis"] == "madde" else "Değeri", chance["expected_value"] / max(info["fee"], 1)
        if ratio >= 1.5:
            text.append(f"{name} {money_text(info['fee'], settings)}; bu kalitede ortanca {money_text(chance['expected_value'], settings)}.")
        else:
            text.append(f"{name} bu kaliteye göre yüksek." if ratio <= .67 else f"{name} kalitesine uygun.")
    if info["demand"] and chance["expected_wage"] and chance["expected_wage"] / info["demand"] >= 1.5:
        text.append("Beklenen maaşı benzerlerinden düşük.")
    if info["left"] is not None and info["left"] <= 12:
        text.append(f"Sözleşmesinin bitmesine {round(info['left'])} ay var.")
    if p.age is not None and p.age <= LIMITS["potansiyel_yas"] and scoring.growth(p) >= 10:
        text.append(f"Gelişebilir (PA {p.pa}).")
    if p.age is not None and p.age >= LIMITS["kaleci_yasli" if info["position"] == "gk" else "yasli"]:
        text.append(f"{p.age} yaşında; kısa vadeli.")
    if p.loan:
        text.append("Şu anda kiralık; asıl kulübüyle görüşülür.")
    return " ".join(text)


def replacements(career, args, settings):
    """Kadrodaki bir oyuncunun yerine: aynı rolde bugün daha iyi olanlar (hazır) ve ayrı bir liste olarak gelecek yatırımları.

    PA yalnız ikinci listede kullanılır; bugün daha kötü olan bir oyuncu hiçbir zaman "daha iyi" diye gösterilmez.
    """
    current = career.player(args.get("id"))
    if current not in career.squad():
        raise InputError("Kadrondan bir oyuncu seç.")
    position, role = career.position_role(args)
    position = position or (current.best and current.best[0])
    role, base_score, base = squad.rate(current, position, role) if position else (None, None, None)
    if base is None:
        raise InputError("Bu oyuncunun özellikleri okunamadı.")
    sort = choice(args, "order", ("firsat", "kalite", "maliyet")) or "firsat"
    search = Search(career, args, position, sort != "kalite")
    ready, future, uncertain = [], [], []

    def rate(p):
        rated = squad.rate(p, position, role)
        if rated[2] is None:
            return None
        better = rated[2] >= base + 1 and rated[1] > base_score
        growing = p.age is not None and p.age <= LIMITS["genc_yas"] and scoring.growth(p) >= 10 and p.pa > max(current.pa or 0, current.ca)
        return (rated, better) if better or growing else None

    for p, (rated, better), terms, known in search.candidates(rate):
        if (better or known) and search.reachable(p, terms):
            info = details(search, p, position, rated, base, f"{current.name} seviyesini", terms)
            value = rank_value(sort, p, info, career, known) if better else p.pa + rated[2] / 1000
            (uncertain if not known else ready if better else future).append((float("-inf") if value is None else value, p, info))
    ready, future, uncertain = map(in_order, (ready, future, uncertain))
    important = [i for i, _ in sorted(scoring.WEIGHTS[role], key=lambda w: -w[1])]

    def compare(p, info):
        change = [(ATTRIBUTES[i], p.shown[i] - current.shown[i]) for i in important if p.shown[i] and current.shown[i]]
        return {**entry(career, p, info, settings), "better": [c for c in change if c[1] >= 2][:5], "worse": [c for c in change if c[1] <= -2][:5],
                "wage_change": info["demand"] - current.wage if info["demand"] is not None and current.wage is not None else None}

    return {"current": career.row(current, position, role), "total": len(ready), "future_total": len(future), "uncertain_total": len(uncertain),
            "hidden": search.hidden, "agreed": search.agreed, "ready": [compare(p, i) for _, p, i in ready[:30]], "future": [compare(p, i) for _, p, i in future[:15]],
            "uncertain": [compare(p, i) for _, p, i in uncertain[:UNCERTAIN_SHOWN]]}
