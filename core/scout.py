"""Akıllı Scout: sekiz ayrı sıralama ve bir oyuncunun yerine alınabilecekler. Mantık: docs/PUANLAMA.md"""

from core import scoring, squad
from core.career import PAGE, InputError, choice, number, rounded
from core.model import ATTRIBUTES, POSITIONS

LIMITS = scoring.LIMITS
MODES = {
    "firsat": "En iyi fiyat/performans", "kalite": "En kaliteli", "hazir": "En iyi hazır transfer", "maliyet": "En düşük toplam maliyet",
    "potansiyel": "En yüksek potansiyel", "genc": "En iyi genç yetenek", "serbest": "En iyi serbest oyuncu", "sozlesme": "Sözleşmesi yakında biten"}
# Bu sıralamalarda kadrodan iyi olma koşulu yoktur.
WITHOUT_FLOOR = ("potansiyel", "genc", "serbest")
FILTERS = ("country", "league", "nation", "club", "min_age", "max_age", "foot", "status", "min_ca", "min_pa", "ends")


def money_text(amount, settings):
    """1234567 → '£1,2 mn'. Kayıttaki tutar sterlindir."""
    euro = settings["currency"] == "EUR"
    value, sign = (amount * settings["rate"], "€") if euro else (amount, "£")
    if value >= 999_500:
        return f"{sign}{value / 1e6:.1f} mn".replace(".", ",")
    return f"{sign}{value / 1000:.0f} bin" if value >= 10_000 else f"{sign}{value:,.0f}".replace(",", ".")


def reputation_limit(career):
    """Tahmin: kadronun en tanınmış oyuncusundan çok daha ünlü biri büyük olasılıkla gelmez."""
    known = [p.reputation for p in career.first_team() if p.reputation]
    return max(known) + LIMITS["itibar_payi"] if known else None


def candidates(career, args, position):
    """(uygun oyuncular, fiyatı ya da maaşı bilinmediği için sınırla karşılaştırılamayanların sayısı)"""
    budget, max_wage = number(args, "budget"), number(args, "max_wage")
    tests = career.filters({k: args[k] for k in FILTERS if args.get(k)})
    limit = reputation_limit(career) if args.get("realistic") == "1" else None
    index = POSITIONS.index(position) if position else None
    unknown, found = 0, []
    for p in career.men:
        if not p.best or (career.club_id is not None and career.club_id in (p.club, p.loan_from)):
            continue
        if index is not None and p.positions[index] < LIMITS["en_az_mevki_notu"]:
            continue
        if (limit is not None and p.reputation is not None and p.reputation > limit) or any(not test(p) for test in tests):
            continue
        if (budget is not None and p.fee is not None and p.fee > budget) or (max_wage is not None and p.wage is not None and p.wage > max_wage):
            continue
        if (budget is not None and p.fee is None) or (max_wage is not None and p.wage is None and not p.free):
            unknown += 1
            continue
        found.append(p)
    return found, unknown


def floors(career, args, position, role):
    """(mevkiye göre istenen en düşük kalite, otomatik mi). Kullanıcı yazmadıysa kadronun o mevkideki seviyesi."""
    chosen = number(args, "min_quality", 0, 100)
    if chosen is not None:
        return lambda code: chosen, False
    eleven = squad.best_eleven(career)
    cache = {}

    def floor(code):
        if code not in cache:
            own = squad.level(career, code, role if code == position else None, eleven)
            # Kulüp yoksa dünya genelinde iyi sayılan bir taban: o gruptaki tavanın dörtte üçü.
            cache[code] = career.market.ceiling[scoring.GROUP[code]] * .75 if own is None else own
        return cache[code]
    return floor, True


def details(career, p, position, rated, least, years, measure):
    role, score, q = rated
    chance = career.market.opportunity(p, position, q, least, career.date)
    cost, estimated = scoring.total_cost(p, years, chance["expected_wage"])
    return {"position": position, "role": role, "score": score, "quality": q, "floor": least, "measure": measure, "chance": chance, "cost": cost, "estimated": estimated,
            "left": scoring.months_left(p, career.date)}


def rank_value(mode, p, info, career):
    """Sıralama değeri (büyük olan üstte); oyuncu bu sıralamaya girmiyorsa None."""
    q, left, code, young = info["quality"], info["left"], info["position"], LIMITS["genc_paylari"]
    if mode == "firsat":
        return info["chance"]["score"]
    if mode == "kalite":
        return q
    if mode == "maliyet":
        return None if info["cost"] is None else -info["cost"]
    if mode == "serbest":
        return q if p.free else None
    if mode == "sozlesme":
        return info["chance"]["score"] if left is not None and left <= LIMITS["sozlesme_ay"] else None
    if p.age is None:
        return None
    if mode == "hazir":
        oldest = LIMITS["kaleci_hazir_yas" if code == "gk" else "hazir_yas"]
        return q if q >= info["floor"] + 1 and p.age <= oldest and p.fee is not None and (p.wage is not None or p.free) else None
    if mode == "potansiyel":
        return p.pa + q / 1000 if p.age <= LIMITS["potansiyel_yas"] else None
    # genc
    if p.age > LIMITS["genc_yas"]:
        return None
    return 100 * (young["potansiyel"] * scoring.percent(p.pa, 100, 180) + young["kalite"] * scoring.percent(q, 40, career.market.ceiling[scoring.GROUP[code]])
                  + young["ucuzluk"] * (info["chance"]["cheap"] or 0))


def ranking(career, args):
    mode = choice(args, "mode", MODES) or "firsat"
    position, role = career.position_role(args)
    years = number(args, "years", 1, 6) or 3
    floor, automatic = floors(career, args, position, role)
    found, unknown = candidates(career, args, position)
    rows = []
    for p in found:
        code = position or p.best[0]
        rated = squad.rate(p, position, role) if position else (p.best[1], p.best[2], scoring.quality(p, p.best[2]))
        if rated[2] is None or (rated[2] < floor(code) and not (automatic and mode in WITHOUT_FLOOR)):
            continue
        info = details(career, p, code, rated, floor(code), years, "Kadro seviyeni" if automatic and career.club_id is not None else "İstenen seviyeyi")
        value = rank_value(mode, p, info, career)
        if value is not None:
            rows.append((value, p, info))
    rows.sort(key=lambda x: (-x[0], -x[1].ca, x[1].id))
    return {"mode": mode, "title": MODES[mode], "unknown": unknown, "floor": rounded(floor(position)) if position else None,
            "automatic": automatic and mode not in WITHOUT_FLOOR}, rows


def scout(career, args, settings):
    info, rows = ranking(career, args)
    page = min(number(args, "page", 0, 10**6) or 0, max(0, (len(rows) - 1) // PAGE))
    return {**info, "total": len(rows), "page": page, "size": PAGE, "rows": [entry(career, p, i, settings) for _, p, i in rows[page * PAGE:(page + 1) * PAGE]]}


def entry(career, p, info, settings):
    chance = info["chance"]
    return {**career.row(p, info["position"], info["role"]), "opportunity": rounded(chance["score"]), "expected_value": chance["expected_value"],
            "expected_wage": chance["expected_wage"], "cost": info["cost"], "cost_estimated": info["estimated"], "gain": rounded(info["quality"] - info["floor"]),
            "reason": reason(p, info, settings)}


def reason(p, info, settings):
    """Puanı oluşturan ölçülerden kısa açıklama; her cümle hesaplanan bir değere dayanır."""
    text, chance, gain = [], info["chance"], info["quality"] - info["floor"]
    if gain >= .5:
        text.append(f"{info['measure']} {squad.comma(gain)} puan aşıyor.")
    if p.free:
        text.append("Bonservis bedeli yok; maaş isteği bilinmiyor.")
    elif p.fee is None:
        text.append("Piyasa değeri kayıttan okunamadı.")
    elif chance["expected_value"]:
        name, ratio = "Serbest kalma bedeli" if p.fee != p.value else "Değeri", chance["expected_value"] / max(p.fee, 1)
        if ratio >= 1.5:
            text.append(f"{name} {money_text(p.fee, settings)}; bu kalitede ortanca {money_text(chance['expected_value'], settings)}.")
        else:
            text.append(f"{name} bu kaliteye göre yüksek." if ratio <= .67 else f"{name} kalitesine uygun.")
    # Gençlerin maaşı alt yapı sözleşmesindendir; yeni sözleşmede isteyeceğini göstermez.
    if p.wage and chance["expected_wage"] and chance["expected_wage"] / p.wage >= 1.5 and (p.age or 99) > LIMITS["genc_yas"]:
        text.append("Maaşı benzerlerinden düşük.")
    if info["left"] is not None and info["left"] <= 12:
        text.append(f"Sözleşmesinin bitmesine {round(info['left'])} ay var.")
    if p.age is not None and p.age <= LIMITS["potansiyel_yas"] and p.pa - p.ca >= 10:
        text.append(f"Gelişebilir (PA {p.pa}).")
    if p.age is not None and p.age >= scoring.VALUE["kaleci_yas_dususu" if info["position"] == "gk" else "yas_dususu"] + 4:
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
    position = position or current.best[0]
    role, base_score, base = squad.rate(current, position, role)
    if base is None:
        raise InputError("Bu oyuncunun özellikleri okunamadı.")
    sort, years = choice(args, "order", ("firsat", "kalite", "maliyet")) or "firsat", number(args, "years", 1, 6) or 3
    found, unknown = candidates(career, args, position)
    ready, future = [], []
    for p in found:
        rated = squad.rate(p, position, role)
        if rated[2] is None:
            continue
        better = rated[2] >= base + 1 and rated[1] > base_score
        growing = not better and p.age is not None and p.age <= LIMITS["genc_yas"] and p.pa > max(current.pa, current.ca) and p.pa - p.ca >= 10
        if better or growing:
            info = details(career, p, position, rated, base, years, f"{current.name} seviyesini")
            value = rank_value(sort, p, info, career) if better else p.pa + rated[2] / 1000
            (ready if better else future).append((float("-inf") if value is None else value, p, info))
    for rows in (ready, future):
        rows.sort(key=lambda x: (-x[0], -x[1].ca, x[1].id))
    important = [i for i, _ in sorted(scoring.WEIGHTS[role], key=lambda w: -w[1])]

    def compare(p, info):
        change = [(ATTRIBUTES[i], p.shown[i] - current.shown[i]) for i in important]
        return {**entry(career, p, info, settings), "better": [c for c in change if c[1] >= 2][:5], "worse": [c for c in change if c[1] <= -2][:5],
                "wage_change": p.wage - current.wage if p.wage is not None and current.wage is not None else None}

    return {"current": career.row(current, position, role), "total": len(ready), "future_total": len(future), "unknown": unknown,
            "ready": [compare(p, i) for _, p, i in ready[:30]], "future": [compare(p, i) for _, p, i in future[:15]]}
