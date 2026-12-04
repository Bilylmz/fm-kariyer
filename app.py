"""FM Kariyer: yalnız yerel bilgisayarda çalışan, salt okunur FM26 aracı."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import unicodedata
import urllib.request
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
import warnings

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "vendor"))
import fmsave

# Son açılan kaydın yolu; uygulama bir dahaki sefere onunla başlar.
LAST_SAVE = Path(os.environ["LOCALAPPDATA"]) / "FM Kariyer" / "son-kayit.txt"
PORT = 8766
LOCK = threading.RLock()
STATE = {"app": "fm-kariyer", "status": "empty", "message": "Sağ üstteki “Kayıt aç” düğmesiyle FM26 kayıt dosyanı seç.", "path": ""}
PLAYERS = []
BY_ID = {}
FINANCES = []


# NFKD bu harfleri ayrıştırmaz; aramada klavyedeki karşılıklarıyla eşleşsinler.
LETTERS = str.maketrans({"ı": "i", "ø": "o", "ł": "l", "æ": "ae", "ə": "e", "đ": "d", "ð": "d", "þ": "th"})


def normalize(value):
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold().translate(LETTERS)) if not unicodedata.combining(c))


def compact(player):
    return {"id": player.uid, "name": player.name or "İsim okunamadı", "age": player.age,
            "club": player.club_short_name or player.club_name, "club_id": player.club_uid,
            "positions": player.natural_positions, "ca": player.ability.current,
            "pa": player.ability.potential, "wage": player.contract.wage if player.contract else None,
            "contract_end": str(player.contract.end) if player.contract and player.contract.end else None,
            "team_slot": player.team_slot, "loan": player.on_loan}


def load_save(path):
    global PLAYERS, BY_ID, FINANCES
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            warnings.simplefilter("ignore", ResourceWarning)
            with fmsave.open(path, strict=True) as save:
                if save.info.game != "FM26":
                    raise ValueError("Bu sürüm yalnız FM26 kayıtlarını destekliyor.")
                managed = list(save.managed_clubs())
                club = next((c for c in managed if c.club_short_name == "Manisa FK"), managed[0] if managed else None)
                players = list(save.players())
                finance = [asdict(row) for row in save.finances() if club and row.club_uid == club.club_uid]
                club_id = club.club_uid if club else None
                squad = [p for p in players if club_id is not None and p.club_uid == club_id]
                details = {"game_date": str(save.info.game_date) if save.info.game_date else None,
                           "build": save.info.build, "club": club.club_short_name if club else "Kulüp seçilmemiş",
                           "club_id": club_id, "manager": club.manager_name if club else None,
                           "player_count": len(players), "squad_count": len(squad),
                           "team_counts": {str(slot): sum(p.team_slot == slot for p in squad) for slot in sorted({p.team_slot for p in squad if p.team_slot is not None})},
                           "squad": [compact(p) for p in squad], "finance_count": len(finance),
                           "last_finance": finance[-1] if finance else None}
        LAST_SAVE.parent.mkdir(exist_ok=True)
        LAST_SAVE.write_text(str(path), encoding="utf-8")
        with LOCK:
            PLAYERS, BY_ID, FINANCES = players, {p.uid: p for p in players}, finance
            STATE.update(details, status="ready", message="Kayıt okundu", warnings=[str(w.message) for w in caught])
    except Exception as error:
        with LOCK:
            PLAYERS, BY_ID, FINANCES = [], {}, []
            STATE.clear()
            STATE.update(app="fm-kariyer", status="error", path=str(path), message=str(error))


def begin_load(path):
    path = Path(path).expanduser()
    if path.suffix.lower() != ".fm" or not path.is_file():
        raise ValueError("Mevcut bir .fm kayıt dosyası seç.")
    with LOCK:
        if STATE["status"] == "loading":
            raise ValueError("Kayıt hâlâ okunuyor; bitmesini bekle.")
        STATE.clear()
        STATE.update(app="fm-kariyer", status="loading", path=str(path), message="Kadro, sözleşmeler ve finans geçmişi okunuyor…")
    threading.Thread(target=load_save, args=(path,), daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, value, status=200):
        data = json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        route = urlsplit(self.path)
        args = {key: values[0] for key, values in parse_qs(route.query).items()}
        if route.path in ("/", "/index.html"):
            data = (ROOT / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)
            return
        if route.path in ("/assets/icon.webp", "/assets/mascot.webp", "/assets/fm-kariyer.ico"):
            data = (ROOT / route.path[1:]).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/x-icon" if route.path.endswith(".ico") else "image/webp")
            self.end_headers()
            self.wfile.write(data)
            return
        with LOCK:
            if route.path == "/api/state":
                return self.respond(STATE)
            if route.path == "/api/finances":
                return self.respond(FINANCES)
            if STATE["status"] != "ready":
                return self.respond({"error": "Önce bir kayıt yükle."}, 409)
            if route.path == "/api/player":
                try:
                    player = BY_ID.get(int(args.get("id", "0")))
                except ValueError:
                    return self.respond({"error": "Geçersiz oyuncu kimliği."}, 400)
                if not player:
                    return self.respond({"error": "Oyuncu bulunamadı."}, 404)
                return self.respond({**compact(player), "attributes": asdict(player.attributes),
                                     "position_ratings": asdict(player.positions), "value": player.transfer_value,
                                     "contract": asdict(player.contract) if player.contract else None})
            if route.path == "/api/players":
                try:
                    results = PLAYERS
                    if args.get("scope") == "squad":
                        results = [p for p in results if STATE["club_id"] is not None and p.club_uid == STATE["club_id"]]
                    query = normalize(args.get("q", ""))
                    if query:
                        results = [p for p in results if query in normalize((p.name or "") + " " + (p.club_name or ""))]
                    position = args.get("position", "")
                    if position:
                        if position not in fmsave.Positions.__dataclass_fields__:
                            raise ValueError("Geçersiz mevki.")
                        results = [p for p in results if getattr(p.positions, position) >= 15]
                    for key, field, condition in [("max_age", "age", lambda a, b: a <= b), ("min_ca", "ca", lambda a, b: a >= b), ("max_wage", "wage", lambda a, b: a <= b)]:
                        if args.get(key):
                            limit = int(args[key])
                            def matches(p):
                                value = p.age if field == "age" else p.ability.current if field == "ca" else p.contract.wage if p.contract else None
                                return value is not None and condition(value, limit)
                            results = [p for p in results if matches(p)]
                    if args.get("better_than"):
                        baseline = BY_ID.get(int(args["better_than"]))
                        if baseline:
                            results = [p for p in results if p.ability.current > baseline.ability.current and p.uid != baseline.uid]
                    sort = args.get("sort", "ca")
                    value = {"wage": lambda p: p.contract.wage if p.contract else None, "age": lambda p: p.age,
                             "name": lambda p: normalize(p.name or "") or None, "pa": lambda p: p.ability.potential,
                             "contract": lambda p: p.contract.end if p.contract else None}.get(sort, lambda p: p.ability.current)
                    descending = args.get("dir", "asc" if sort in ("wage", "age", "name", "contract") else "desc") == "desc"
                    results = sorted(results, key=lambda p: -p.ability.current)
                    # Değeri bilinmeyen oyuncular iki yönde de sonda kalır.
                    results = (sorted((p for p in results if value(p) is not None), key=value, reverse=descending)
                               + [p for p in results if value(p) is None])
                    page = max(0, int(args.get("page", "0")))
                    return self.respond({"total": len(results), "page": page, "rows": [compact(p) for p in results[page * 60:page * 60 + 60]]})
                except ValueError:
                    return self.respond({"error": "Geçersiz filtre. Sayı alanlarına tam sayı yaz."}, 400)
        self.respond({"error": "Bulunamadı"}, 404)

    def do_POST(self):
        origin = self.headers.get("Origin")
        if origin and origin != f"http://127.0.0.1:{PORT}":
            return self.respond({"error": "İstek kaynağı kabul edilmedi."}, 403)
        try:
            if self.headers.get("Content-Type") != "application/json":
                raise ValueError("JSON istek gerekli.")
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192:
                raise ValueError("Geçersiz istek boyutu.")
            body = json.loads(self.rfile.read(size))
            if self.path == "/api/load":
                begin_load(body["path"])
                return self.respond({"ok": True})
            if self.path == "/api/browse":
                chooser = "import tkinter as t;from tkinter import filedialog;r=t.Tk();r.withdraw();r.attributes('-topmost',True);print(filedialog.askopenfilename(title='FM26 kayıt dosyasını seç',filetypes=[('FM kaydı','*.fm')]));r.destroy()"
                result = subprocess.run([sys.executable, "-X", "utf8", "-c", chooser], capture_output=True, text=True, encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
                if result.returncode:
                    raise ValueError("Dosya seçici açılamadı; dosya yolunu kullanabilirsin.")
                return self.respond({"path": result.stdout.strip()})
            self.respond({"error": "Bulunamadı"}, 404)
        except (ValueError, KeyError, OSError) as error:
            self.respond({"error": str(error)}, 400)


def open_window():
    return subprocess.Popen([str(ROOT / "pencere" / "FM Kariyer.exe"), f"http://127.0.0.1:{PORT}"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    # Windows, SO_REUSEADDR açıkken aynı porta ikinci bir kopyanın bağlanmasına izin verir.
    ThreadingHTTPServer.allow_reuse_address = False
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/state", timeout=2) as response:
                if json.load(response).get("app") != "fm-kariyer":
                    raise RuntimeError("8766 bağlantı noktası başka bir uygulama tarafından kullanılıyor.")
            if not args.no_browser:
                open_window()  # Pencere zaten açıksa onu öne getirir.
            sys.exit(0)
        except Exception:
            raise RuntimeError("Uygulama başlatılamadı: 8766 bağlantı noktası kullanımda.")
    if LAST_SAVE.is_file():
        last = Path(LAST_SAVE.read_text(encoding="utf-8"))
        if last.is_file():
            begin_load(last)
    if not args.no_browser:
        window = open_window()
        threading.Thread(target=lambda: (window.wait(), server.shutdown()), daemon=True).start()
    try:
        server.serve_forever()
    finally:
        server.server_close()
