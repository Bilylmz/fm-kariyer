"""Kadro analizi: diziliş, en iyi ilk 11, yedekler ve transfer öncelikleri."""

from collections import Counter, defaultdict

from core import scoring
from core.career import InputError, rounded
from core.model import COMPETENT, POSITIONS

DEFAULT = "4-2-3-1"
IMPOSSIBLE = 1000.0
AGES = ((20, "20 ve altı"), (23, "21–23"), (27, "24–27"), (30, "28–30"), (99, "31 ve üstü"))


def assign(costs):
    """Macar yöntemi: her satıra ayrı bir sütun vererek toplam maliyeti en aza indirir. Satır sayısı sütun sayısını aşamaz."""
    rows, columns = len(costs), len(costs[0])
    u, v, match, way = [0.0] * (rows + 1), [0.0] * (columns + 1), [0] * (columns + 1), [0] * (columns + 1)
    for i in range(1, rows + 1):
        match[0], j0 = i, 0
        least, used = [float("inf")] * (columns + 1), [False] * (columns + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = match[j0], float("inf"), 0
            for j in range(1, columns + 1):
                if not used[j]:
                    cost = costs[i0 - 1][j - 1] - u[i0] - v[j]
                    if cost < least[j]:
                        least[j], way[j] = cost, j0
                    if least[j] < delta:
                        delta, j1 = least[j], j
            for j in range(columns + 1):
                if used[j]:
                    u[match[j]] += delta
                    v[j] -= delta
                else:
                    least[j] -= delta
            j0 = j1
            if match[j0] == 0:
                break
        while j0:
            match[j0] = match[way[j0]]
            j0 = way[j0]
    return {match[j] - 1: j - 1 for j in range(1, columns + 1) if match[j]}


def formations(career):
    """Seçilebilecek dizilişler: önce kayıttaki taktikler, sonra hazır dizilişler. Rol None ise oyuncunun en iyi rolü alınır."""
    result = {f"save-{i}": {"name": f"Kayıttaki {i + 1}. taktik", "detail": t["name"], "slots": t["slots"]}
              for i, t in enumerate(career.tactics.get(career.club_id, []))}
    result.update({name: {"name": name, "detail": None, "slots": [(code, None) for code in codes]} for name, codes in scoring.FORMATIONS.items()})
    return result


def slots_of(career):
    """(diziliş kimliği, [(mevki, rol)]). Kullanıcının seçimi yoksa kayıttaki taktik, o da yoksa 4-2-3-1."""
    available, saved = formations(career), career.plan.get("formation")
    if saved not in available:
        name = "save-0" if "save-0" in available else DEFAULT
        return name, available[name]["slots"]
    slots, roles = available[saved]["slots"], career.plan.get("roles")
    if roles and len(roles) == 11:
        slots = [(code, role if role in scoring.POSITION_INFO[code]["roller"] else None) for (code, _), role in zip(slots, roles)]
    return saved, slots


def check_plan(career, body):
    if career.club_id is None:
        raise InputError("Önce yönettiğin kulübü seç.")
    available = formations(career)
    name, roles = body.get("formation"), body.get("roles")
    if name not in available:
        raise InputError("Geçersiz diziliş.")
    if roles is None:
        return {"formation": name}
    codes = [code for code, _ in available[name]["slots"]]
    if not isinstance(roles, list) or len(roles) != 11 or any(r and r not in scoring.POSITION_INFO[c]["roller"] for c, r in zip(codes, roles)):
        raise InputError("Geçersiz rol seçimi.")
    return {"formation": name, "roles": roles}


def rate(player, position, role):
    """(rol, puan, kalite). Rol verilmezse oyuncunun o mevkideki en iyi rolü."""
    if role:
        score = scoring.role_score(player, position, role)
    else:
        role, score = scoring.best_at(player, position)
    return role, score, scoring.quality(player, position, score)


def pick(players, slots):
    """Toplam kalitesi en yüksek on bir: {sıra: (oyuncu, rol, puan, kalite)}. Mevkide oynayamayan (12 altı) oyuncu yazılmaz."""
    if not players:
        return {}
    ratings = {(i, p.id): rate(p, *slot) for i, slot in enumerate(slots) for p in players}
    able = lambda i, p: p.rating(slots[i][0]) >= COMPETENT and ratings[i, p.id][2] is not None
    costs = [[100 - ratings[i, p.id][2] if able(i, p) else IMPOSSIBLE for p in players] + [IMPOSSIBLE] * max(0, len(slots) - len(players))
             for i in range(len(slots))]
    return {i: (players[j], *ratings[i, players[j].id]) for i, j in assign(costs).items() if j < len(players) and able(i, players[j])}


def best_eleven(career):
    name, slots = slots_of(career)
    return name, slots, pick(career.first_team(), slots)


def level(career, position, role, eleven):
    """Kadronun bu mevkideki seviyesi: ilk 11'de o mevkinin en zayıf oyuncusu; dizilişte yoksa kadronun o mevkideki en iyisi;
    o da yoksa ilk 11 ortalaması. Kulüp seçili değilse ya da kadro boşsa None."""
    _, slots, chosen = eleven
    if not chosen:
        return None
    values = [rate(entry[0], position, role)[2] for i, entry in chosen.items() if slots[i][0] == position]
    if values:
        return min(values)
    able = [rate(p, position, role)[2] for p in career.first_team() if p.rating(position) >= COMPETENT]
    return max(able) if able else sum(entry[3] for entry in chosen.values()) / len(chosen)


def analyse(career):
    if career.club_id is None:
        raise InputError("Önce yönettiğin kulübü seç.")
    squad = career.first_team()
    name, slots, first = best_eleven(career)
    used = {entry[0].id for entry in first.values()}
    second = pick([p for p in squad if p.id not in used], slots)
    left = {p.id: scoring.months_left(p, career.date) for p in squad}

    def card(entry):
        if not entry:
            return None
        p, role, score, quality = entry
        return {"id": p.id, "name": p.name, "age": p.age, "ca": p.ca, "role": scoring.ROLES[role]["ad"], "score": rounded(score), "quality": rounded(quality),
                "wage": p.wage, "end": p.end, "expiring": left[p.id] is not None and left[p.id] <= 12, "loan": p.loan}

    table = [{"position": position, "role": role, "first": card(first.get(i)), "second": card(second.get(i)),
              "gap": rounded(first[i][3] - second[i][3]) if i in first and i in second else None} for i, (position, role) in enumerate(slots)]
    depth = []
    for position in POSITIONS:
        able = sorted(((rate(p, position, None)[2], p) for p in squad if p.rating(position) >= COMPETENT), key=lambda x: -x[0])
        if able:
            depth.append({"position": position, "count": len(able), "players": [{"id": p.id, "name": p.name, "quality": rounded(q)} for q, p in able[:3]]})
    ages = Counter(next(label for limit, label in AGES if p.age <= limit) for p in squad if p.age is not None)
    paid, groups = sorted((p for p in squad if p.wage), key=lambda p: -p.wage), defaultdict(int)
    for p in paid:
        groups[scoring.GROUP[p.best[0]] if p.best else "Diğer"] += p.wage
    average = sum(entry[3] for entry in first.values()) / len(first) if first else None
    return {
        "formation": name, "formations": [{"id": key, "name": f["name"], "detail": f["detail"]} for key, f in formations(career).items()],
        "slots": table, "average": rounded(average), "depth": depth, "size": len(squad),
        "ages": [{"label": label, "count": ages[label]} for _, label in AGES],
        "expiring": [{"id": p.id, "name": p.name, "end": p.end, "wage": p.wage, "loan": p.loan}
                     for p in sorted((p for p in squad if left[p.id] is not None and left[p.id] <= 12), key=lambda p: p.end)],
        "wages": {"total": sum(p.wage for p in paid), "unknown": len(squad) - len(paid),
                  "groups": [{"label": g, "wage": w} for g, w in sorted(groups.items(), key=lambda g: -g[1])],
                  "top": [{"id": p.id, "name": p.name, "wage": p.wage} for p in paid[:5]]},
        "priorities": priorities(slots, first, second, average, left)}


def priorities(slots, first, second, average, left):
    """Her mevki için gerekçeli öncelik puanı. Kurallar ve puanlar veri/puanlama.json > oncelik."""
    rule, found = scoring.PRIORITY, {}
    for i, (position, _) in enumerate(slots):
        points, reasons = 0.0, []
        if i not in first:
            points, reasons = 20.0, ["Bu mevkide oynayabilen oyuncu yok"]
        else:
            p, quality, backup = first[i][0], first[i][3], second.get(i)
            if average - quality >= 1:
                points += (average - quality) * rule["ortalama_alti"]
                reasons.append(f"ilk 11 ortalamasının {comma(average - quality)} altında")
            if not backup:
                points += rule["yedek_yok"]
                reasons.append("yedeği yok")
            elif quality - backup[3] >= rule["yedek_siniri"]:
                points += (quality - backup[3]) * rule["yedek_farki"]
                reasons.append(f"yedeği {comma(quality - backup[3])} puan geride")
            if p.age is not None and p.age >= rule["kaleci_yas" if position == "gk" else "yas"]:
                points += rule["yas_puani"]
                reasons.append(f"{p.age} yaşında")
            if p.loan:
                points += rule["kiralik_puani"]
                reasons.append("kiralık, dönebilir")
            elif left[p.id] is not None and left[p.id] <= 12:
                points += rule["sozlesme_puani"]
                reasons.append(f"sözleşmesinin bitmesine {round(left[p.id])} ay var")
        if points and (position not in found or found[position]["points"] < points):
            found[position] = {"position": position, "points": rounded(points), "reasons": reasons,
                               "player": first[i][0].id if i in first else None, "name": first[i][0].name if i in first else None}
    return sorted(found.values(), key=lambda x: -x["points"])[:5]


def comma(value):
    return f"{value:.1f}".replace(".", ",")
