"""FM Kariyer: yalnız yerel bilgisayarda çalışan, salt okunur FM26 aracı.

app.py            uygulamayı ve penceresini açar
app.py --oku …    kaydı okuyup sonucu standart çıktıya yazan alt süreç (uygulama kendisi başlatır)
"""

import argparse
from contextlib import contextmanager
from datetime import date
import gc
import hashlib
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import traceback
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from core import export, kayit, scout, squad, store
from core.career import Career, InputError

# Son açılan kaydın yolu; uygulama bir dahaki sefere onunla başlar.
LAST_SAVE = store.FOLDER / "son-kayit.txt"
# Son okunan kaydın sonucu; dosya değişmediyse yeniden okunmaz.
CACHE = store.FOLDER / "son-kayit.onbellek"
HIDDEN = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
# Her açılışta yeni: tarayıcıdaki bir site ya da başka bir program bu anahtar olmadan veriye ulaşamaz.
TOKEN = secrets.token_urlsafe(24)
PORT = 0
LOCK = threading.RLock()
STATE = {"status": "empty", "message": "Sağ üstteki “Kayıt aç” düğmesiyle FM26 kayıt dosyanı seç.", "path": "", "notice": "", "load": 0}
CAREER = STORE = READER = None
SETTINGS = store.load_settings()
FILES = {"/": ("index.html", "text/html; charset=utf-8"), "/arayuz/stil.css": ("arayuz/stil.css", "text/css; charset=utf-8"),
         "/arayuz/uygulama.js": ("arayuz/uygulama.js", "text/javascript; charset=utf-8"), "/assets/icon.webp": ("assets/icon.webp", "image/webp"),
         "/assets/mascot.webp": ("assets/mascot.webp", "image/webp"), "/assets/fm-kariyer.ico": ("assets/fm-kariyer.ico", "image/x-icon")}


# --- Kayıt yükleme -------------------------------------------------------------------


def cache_key(path):
    """Kayıt dosyası, okuyucu ya da puanlama ağırlıkları değişince değişir."""
    info, code = path.stat(), hashlib.blake2b()
    for file in sorted([*(ROOT / "core").glob("*.py"), *(ROOT / "veri").glob("*.json"), *(ROOT / "vendor/fmsave").rglob("*.py")]):
        code.update(file.read_bytes())
    return f"{path}|{info.st_size}|{info.st_mtime_ns}|{code.hexdigest()}"


def cached(key):
    """Önbellek bu kayda aitse ve sağlamsa iki parçası; değilse None, kayıt yeniden okunur."""
    try:
        with CACHE.open("rb") as file:
            if file.readline() != key.encode("utf-8") + b"\n":
                return None
            found = kayit.unpack(file.readline()), kayit.unpack(file.readline())
            return found if "players" in found[0] and "members" in found[1] else None
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError):
        return None


@contextmanager
def parts(path):
    """Okunan kaydın parçaları: önbellekten ya da okuyucu süreçten."""
    global READER
    key = cache_key(path)
    if found := cached(key):
        yield iter(found)
        return
    READER = subprocess.Popen([sys.executable, "-X", "utf8", str(ROOT / "app.py"), "--oku", str(path), str(CACHE), key],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **HIDDEN)
    with READER:
        yield map(kayit.unpack, READER.stdout)


def load_save(path, number):
    """Kaydı ayrı süreçte okutur. Okuma başarısız olursa açık kariyer olduğu gibi kalır."""
    global CAREER, STORE
    career = None
    try:
        with parts(path) as stream:
            data = next(stream)
            if "hata" in data:
                raise InputError(data["hata"])
            career = Career(data)
            kept = store.Store(career)
            store.FOLDER.mkdir(parents=True, exist_ok=True)
            LAST_SAVE.write_text(str(path), encoding="utf-8")
            with LOCK:
                CAREER, STORE = career, kept
                STATE.update(status="ready", message="", path=str(path), notice="", load=number)
            # Binlerce kalıcı nesneyi her çöp toplamada yeniden taramak aramaları yavaşlatır.
            gc.collect()
            gc.freeze()
            data = next(stream)
            with LOCK:
                career.add_leagues(data if "members" in data else {"leagues": {}, "members": {}, "failed": True})
    except Exception as error:
        if not isinstance(error, (InputError, StopIteration, ValueError)):
            traceback.print_exc()
        text = str(error) if isinstance(error, InputError) else "Kayıt okunamadı. Dosya bozuk olabilir; oyundan yeniden kaydedip dene."
        with LOCK:
            if career is not None and CAREER is career:
                career.add_leagues({"leagues": {}, "members": {}, "failed": True})
            elif CAREER is not None:
                STATE.update(status="ready", message="", notice=f"{path.name} açılamadı: {text} Önceki kariyer açık kaldı.")
            else:
                STATE.update(status="error", message=text, path=str(path))


def begin_load(value):
    path = Path(value)
    if path.suffix.lower() != ".fm" or not path.is_file():
        raise InputError("Mevcut bir .fm kayıt dosyası seç.")
    with LOCK:
        if STATE["status"] == "loading" or (CAREER and not CAREER.leagues_ready):
            raise InputError("Kayıt hâlâ okunuyor; bitmesini bekle.")
        STATE.update(status="loading", message="Oyuncular, sözleşmeler ve finans geçmişi okunuyor…", notice="")
        number = STATE["load"] + 1
    threading.Thread(target=load_save, args=(path, number), daemon=True).start()


def open_last():
    """İlk sayfa isteğinde son kaydı açar. İkinci kez başlatılan kopya sayfa istemez, kaydı da boşuna okumaz."""
    with LOCK:
        if STATE["status"] != "empty" or STATE["load"] or not LAST_SAVE.is_file():
            return
        try:
            begin_load(LAST_SAVE.read_text(encoding="utf-8"))
        except (InputError, OSError, ValueError):
            STATE["message"] = "Son açtığın kayıt yerinde yok. “Kayıt aç” ile yeni bir kayıt seç."


# --- API -----------------------------------------------------------------------------


def state():
    result = {**STATE, "settings": SETTINGS}
    if STATE["status"] == "ready":
        result.update(date=CAREER.date, build=CAREER.build, players=len(CAREER.players), managed=CAREER.managed, club=CAREER.manager, leagues_ready=CAREER.leagues_ready,
                      missing=CAREER.missing, warnings=len(CAREER.warnings), budget=CAREER.budget(), squad=[CAREER.row(p) for p in sorted(CAREER.squad(), key=lambda p: -p.ca)])
    return result


GET = {
    "/api/options": lambda args: CAREER.options(),
    "/api/players": lambda args: CAREER.search(args),
    "/api/player": lambda args: CAREER.profile(CAREER.player(args.get("id"))),
    "/api/compare": lambda args: [CAREER.profile(p) for p in CAREER.several(args)],
    "/api/scout": lambda args: scout.scout(CAREER, args, SETTINGS),
    "/api/replacements": lambda args: scout.replacements(CAREER, args, SETTINGS),
    "/api/squad": lambda args: squad.analyse(CAREER),
    "/api/lists": lambda args: STORE.lists(),
    "/api/finances": lambda args: CAREER.finances(),
}


def set_club(body):
    STORE.select_club(body.get("id"))
    return state()


def set_settings(body):
    global SETTINGS
    SETTINGS = store.save_settings(body)
    return SETTINGS


def set_plan(body):
    STORE.set_plan(squad.check_plan(CAREER, body))
    return squad.analyse(CAREER)


POST = {"/api/club": set_club, "/api/plan": set_plan, "/api/lists": lambda body: STORE.change(body)}


def dialog(kind, **options):
    """Windows dosya penceresi. tkinter kendi sürecinde çalışır; uygulama beklerken donmaz."""
    code = ("import json,sys,tkinter as t;from tkinter import filedialog as f;r=t.Tk();r.withdraw();r.attributes('-topmost',True);"
            "print(getattr(f,sys.argv[1])(**json.loads(sys.argv[2])));r.destroy()")
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", code, kind, json.dumps(options)], capture_output=True, text=True, encoding="utf-8", **HIDDEN)
    if result.returncode:
        raise InputError("Dosya penceresi açılamadı.")
    return result.stdout.strip()


def save_export(body):
    kind, form, args = body.get("kind"), body.get("format"), body.get("args") or {}
    if kind not in export.KINDS or not isinstance(args, dict):
        raise InputError("Geçersiz dışa aktarma türü.")
    with LOCK:
        if CAREER is None:
            raise InputError("Önce bir kayıt aç.")
        info = export.metadata(CAREER, SETTINGS)
        data = export.render(export.build(CAREER, STORE, SETTINGS, kind, {k: str(v) for k, v in args.items()}), info, form)
    club = "".join(c for c in info["Kariyer kulübü"] if c not in '<>:"/\\|?*')
    path = dialog("asksaveasfilename", title="Dışa aktar", defaultextension="." + form, filetypes=[[form.upper(), "*." + form]],
                  initialfile=f"{club} {export.KINDS[kind]} {info['Kariyer tarihi']}.{form}")
    if not path:
        return {"saved": None}
    try:
        Path(path).write_bytes(data)
    except OSError:
        raise InputError("Dosya yazılamadı. Aynı dosya başka bir programda açıksa kapatıp yeniden dene.") from None
    return {"saved": Path(path).name}


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "FMKariyer", ""
    timeout = 60

    def log_message(self, *args):
        pass

    def respond(self, value, status=200):
        self.send(json.dumps(value, ensure_ascii=False, default=self.encode).encode("utf-8"), "application/json; charset=utf-8", status)

    @staticmethod
    def encode(value):
        if isinstance(value, date):
            return value.isoformat()
        raise TypeError(type(value))

    def send(self, data, kind, status=200, headers=()):
        self.send_response(status)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                            ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"), *headers):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        """Yalnız kendi penceremiz: doğru adres, varsa doğru kaynak ve bu açılışın anahtarı."""
        home = f"127.0.0.1:{self.server.server_address[1]}"
        if self.headers.get("Host") != home or self.headers.get("Origin") not in (None, f"http://{home}"):
            return False
        cookie = SimpleCookie(self.headers.get("Cookie") or "").get("fm")
        return cookie is not None and secrets.compare_digest(cookie.value.encode(), TOKEN.encode())

    def handle_safely(self, work):
        try:
            work()
        except InputError as error:
            self.respond({"error": str(error)}, 400)
        except ConnectionError:
            pass  # Pencere yanıtı beklemeden kapandı.
        except Exception:
            traceback.print_exc()
            self.respond({"error": "Beklenmeyen bir hata oluştu. Kaydı yeniden okumayı dene."}, 500)

    def do_GET(self):
        self.handle_safely(self.get)

    def do_POST(self):
        self.handle_safely(self.post)

    def get(self):
        route = urlsplit(self.path)
        args = {key: values[0] for key, values in parse_qs(route.query, max_num_fields=60).items()}
        if route.path == "/" and secrets.compare_digest(args.get("anahtar", "").encode(), TOKEN.encode()):
            return self.send(b"", "text/plain", 303, [("Set-Cookie", f"fm={TOKEN}; HttpOnly; SameSite=Strict; Path=/"), ("Location", "/")])
        if not self.allowed():
            return self.respond({"error": "Bu adres yalnız FM Kariyer penceresinden açılır."}, 403)
        if route.path in FILES:
            if route.path == "/":
                open_last()
            name, kind = FILES[route.path]
            return self.send((ROOT / name).read_bytes(), kind)
        with LOCK:
            if route.path == "/api/state":
                return self.respond(state())
            if route.path not in GET:
                return self.respond({"error": "Bulunamadı."}, 404)
            if STATE["status"] != "ready":
                return self.respond({"error": "Önce bir kayıt aç."}, 409)
            result = GET[route.path](args)
        self.respond(result)

    def post(self):
        if not self.allowed():
            return self.respond({"error": "İstek kaynağı kabul edilmedi."}, 403)
        size = self.headers.get("Content-Length", "")
        if self.headers.get_content_type() != "application/json" or not size.isdigit() or not 0 < int(size) <= 16384:
            raise InputError("Geçersiz istek.")
        try:
            body = json.loads(self.rfile.read(int(size)))
        except ValueError:
            raise InputError("Geçersiz istek.") from None
        if not isinstance(body, dict):
            raise InputError("Geçersiz istek.")
        if self.path == "/api/load":
            begin_load(str(body.get("path", "")))
            return self.respond({"ok": True})
        if self.path == "/api/browse":
            return self.respond({"path": dialog("askopenfilename", title="FM26 kayıt dosyasını seç", filetypes=[["FM kaydı", "*.fm"]])})
        if self.path == "/api/export":
            return self.respond(save_export(body))
        with LOCK:
            if self.path == "/api/settings":
                return self.respond(set_settings(body))
            if self.path not in POST:
                return self.respond({"error": "Bulunamadı."}, 404)
            if STATE["status"] != "ready":
                return self.respond({"error": "Önce bir kayıt aç."}, 409)
            result = POST[self.path](body)
        self.respond(result)


def stop_reader():
    if READER and READER.poll() is None:
        READER.kill()


def main():
    global PORT
    # Boş bir bağlantı noktasını Windows seçer; sabit bir numara başka programlarla çakışabilirdi.
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    PORT = server.server_address[1]
    address = f"http://127.0.0.1:{PORT}/?anahtar={TOKEN}"
    if ARGS.no_browser:
        print(address, flush=True)
    else:
        # Pencere zaten açıksa yeni süreç onu öne getirip hemen kapanır; bu kopya da kapanır.
        window = subprocess.Popen([str(ROOT / "pencere" / "FM Kariyer.exe"), address])
        threading.Thread(target=lambda: (window.wait(), server.shutdown()), daemon=True).start()
    try:
        server.serve_forever()
    finally:
        stop_reader()
        server.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--oku", nargs=3, metavar=("KAYIT", "ONBELLEK", "ANAHTAR"))
    ARGS = parser.parse_args()
    if ARGS.oku:
        gc.disable()  # Kısa ömürlü süreç: çöp toplamak okumayı yavaşlatır.
        from core import reader
        reader.send(ARGS.oku[0], sys.stdout.buffer, *ARGS.oku[1:])
    else:
        main()
