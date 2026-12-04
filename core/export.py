"""CSV ve JSON dışa aktarma. Dosyalarda kişisel klasör yolu bulunmaz."""

import csv
import io
import json

from core import scoring, scout
from core.career import InputError, LABELS
from core.model import ATTRIBUTE_INDEX

KINDS = {"squad": "Kadro", "players": "Oyuncu arama", "scout": "Akıllı scout", "lists": "Takip listesi", "compare": "Karşılaştırma", "finance": "Finans"}
LIMIT = 5000
FINANCE = {"month": "Ay", "total_income": "Gelir", "total_expenditure": "Gider", "net": "Net", "net_transfers": "Net transfer", "wage_bill": "Maaş gideri",
           "transfer_budget_remaining": "Kalan transfer bütçesi", "wage_budget_weekly": "Maaş bütçesi / hafta", "wage_payroll_weekly": "Maaş yükü / hafta", "balance": "Kasa"}


def position_name(code):
    return scoring.POSITION_INFO[code]["ad"] if code else None


def build(career, store, settings, kind, args):
    """Satırlar; bilinmeyen değerler boştur."""
    rate = settings["rate"] if settings["currency"] == "EUR" else 1

    def money(value):
        return None if value is None else round(value * rate)

    def columns(row):
        return {"Oyuncu": row["name"], "Yaş": row["age"], "Kulüp": row["club"], "Kiralık": "evet" if row["loan"] else "hayır", "Lig": row["league"],
                "Ülke": row["country"], "Uyruk": row["nation"], "Mevkiler": " / ".join(map(position_name, row["positions"])), "CA": row["ca"], "PA": row["pa"],
                "Değerlendirilen mevki": position_name(row["position"]), "Rol": row["role"], "Rol puanı (FM Kariyer)": row["score"],
                "Kalite (FM Kariyer)": row["quality"], "Piyasa değeri": money(row["value"]), "Değer güvenilir mi": "hayır" if row["doubt"] else "evet",
                "Maaş / hafta": money(row["wage"]), "Sözleşme sonu": row["end"]}

    if kind == "squad":
        return [columns(career.row(p)) for p in sorted(career.squad(), key=lambda p: -p.ca)]
    if kind == "players":
        position, role = career.position_role(args)
        return [columns(career.row(p, position, role)) for p in career.find(args)[:LIMIT]]
    if kind == "scout":
        info, rows, uncertain = scout.ranking(career, args)
        entries = [(title, n, scout.entry(career, p, i, settings)) for title, part in (("bilinen", rows[:LIMIT]), ("doğrulanamadı", uncertain[:LIMIT]))
                   for n, (_, p, i) in enumerate(part, 1)]
        return [{"Sıralama": info["title"], "Bedel": title, "Sıra": n, **columns(e), "Bilinen en düşük bedel": money(e["fee"]),
                 "Bedelin dayanağı": {"deger": "piyasa değeri", "madde": "serbest kalma maddesi", "serbest": "kulüpsüz"}.get(e["fee_basis"]),
                 "Yeni maaş / hafta (tahmini)": money(e["demand"]), "Gelme olasılığı (tahmini)": e["chance_level"], "Fiyat/performans (FM Kariyer)": e["opportunity"],
                 "Benzer kalitede ortanca değer": money(e["expected_value"]), "Toplam maliyet (tahmini)": money(e["cost"]),
                 "Kulübün isteyeceği bedel": "bilinmiyor", "Gerekçe": e["reason"]} for title, n, e in entries]
    if kind == "lists":
        saved = store.lists()
        names, result = {entry["id"]: entry["name"] for entry in saved["lists"]}, []
        blank = dict.fromkeys(columns(career.row(career.players[0])))
        for item in saved["items"]:
            player = columns(item["player"]) if item["player"] else {**blank, "Oyuncu": item["name"], "Kulüp": "Bu kayıtta bulunamadı"}
            change = item["since_last"] or {}
            result.append({"Liste": names[item["list"]], "Öncelik": {1: "yüksek", 2: "orta", 3: "düşük"}[item["priority"]], **player, "Not": item["note"],
                           "Eklendi": item["added"], "Önceki kayıt": change.get("date"), "CA değişimi": change.get("ca"), "PA değişimi": change.get("pa"),
                           "Değer değişimi": money(change.get("value")), "Maaş değişimi": money(change.get("wage"))})
        return result
    if kind == "compare":
        players = career.several(args)
        facts = {f"{p.name} (#{p.id})": (p, columns(career.row(p))) for p in players}
        rows = [{"Bilgi": key, **{name: f[key] for name, (_, f) in facts.items()}} for key in next(iter(facts.values()))[1] if key != "Oyuncu"]
        return rows + [{"Bilgi": label, **{name: p.shown[ATTRIBUTE_INDEX[key]] or None for name, (p, _) in facts.items()}}
                       for key, label in {k: v for group in LABELS.values() for k, v in group.items()}.items()]
    if kind == "finance":
        return [{label: row[key] if key == "month" else money(row[key]) for key, label in FINANCE.items()} for row in career.finances()]
    raise InputError("Geçersiz dışa aktarma türü.")


def metadata(career, settings):
    return {"Veri kaynağı": "FM Kariyer (yerel kayıt dosyası)", "Oyun sürümü": f"FM26 {career.build or ''}".strip(), "Kariyer tarihi": str(career.date or "bilinmiyor"),
            "Kariyer kulübü": career.club_name(career.club_id) or "seçilmedi", "Para birimi": f"EUR (tahmini kur {settings['rate']})" if settings["currency"] == "EUR" else "GBP"}


def cell(value):
    """Türkçe Excel ondalıkta virgül bekler. =, +, -, @ ile başlayan metinler formül sayılmasın diye tırnakla korunur."""
    if isinstance(value, float):
        return str(value).replace(".", ",")
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def render(rows, info, form):
    if not rows:
        raise InputError("Dışa aktarılacak kayıt yok.")
    if form == "json":
        return json.dumps({"bilgi": info, "kayitlar": rows}, ensure_ascii=False, indent=2, default=str).encode("utf-8")
    if form != "csv":
        raise InputError("Dosya türü CSV ya da JSON olmalı.")
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";", lineterminator="\r\n")
    writer.writerow([cell(name) for name in (*rows[0], *info)])
    writer.writerows([cell(value) for value in (*row.values(), *info.values())] for row in rows)
    return out.getvalue().encode("utf-8-sig")
