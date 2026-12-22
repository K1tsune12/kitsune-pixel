"""
The browser remote: the same interface the app window shows, served over HTTP so a phone or another computer on the
network can drive the display.

- Off until the user turns it on. Then it listens on every network interface, on port 47390 by default.
- A browser gets in with the 6-digit code shown in the app's settings (or by opening the link in the QR code, which
  carries it). It then keeps a cookie, so the code is asked once per browser. A new code signs every browser out.
- Wrong codes are limited (a few per minute, per address and in all), so the code cannot be guessed by trying.
- Calls are POST /api/<method> with the arguments as a JSON list; pushed events come through Server-Sent Events.
  A request without the X-KP header is refused, which keeps other web pages from calling the API through the browser.
- Everything that would open a window on the computer (file dialogs, the data folder) or close the app is not
  offered; the remote page uploads and downloads files instead.

The secrets live in remote.json in the data folder, apart from settings.json, which the interface reads whole.

Without a window (the core the Decky plugin runs, see headless.py) the server is the only way in, so it always
runs: the plugin on the same machine signs its calls with a token it handed the core at start (X-KP-Token, from
127.0.0.1 only), and the remote setting decides whether other machines are let in.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import io
import json
import logging
import mimetypes
import queue
import secrets
import socket
import sys
import threading
import time
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

log = logging.getLogger(__name__)

DEFAULT_PORT = 47390
COOKIE = "kp_remote"
MAX_TOKENS = 20
MAX_BODY = 60 * 1024 * 1024  # an imported GIF, base64
LOGIN_LIMIT = 5  # wrong codes per address per minute
LOGIN_LIMIT_ALL = 20  # wrong codes in all per minute
# methods the remote never calls: they open windows on the computer, close the app or manage the remote itself
BLOCKED = {"quit_app", "open_data_folder", "import_files", "export_item", "pick_mascot", "set_autostart",
           "remote_info", "set_remote", "new_remote_code", "set_steam_game"}
# the plugin that runs the windowless core manages the remote and says what Steam runs, but it has no windows to open
LOCAL_BLOCKED = BLOCKED - {"remote_info", "set_remote", "new_remote_code", "set_steam_game"}
TOKEN_HEADER = "X-KP-Token"


_calling = threading.local()


def caller() -> str | None:
    """The browser whose request is running on this thread, None for the app window."""
    return getattr(_calling, "client", None)


def new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def is_loopback(address: str) -> bool:
    return address.startswith("127.") or address in ("::1", "::ffff:127.0.0.1")


def lan_addresses() -> list[str]:
    """The computer's addresses on the local network, the most likely one first."""
    found: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))  # no packet is sent: this only picks the outgoing interface
            found.append(probe.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = info[4][0]
            if address not in found:
                found.append(address)
    except OSError:
        pass
    return [a for a in found if not a.startswith("127.")] or ["127.0.0.1"]


class RemoteConfig:
    """remote.json: whether the remote is on, its port, the code and the browsers signed in (hashed)."""

    def __init__(self, folder: Path):
        self.path = Path(folder) / "remote.json"
        self._lock = threading.Lock()
        data = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        self.enabled = bool(data.get("enabled", False))
        port = data.get("port", DEFAULT_PORT)
        self.port = port if isinstance(port, int) and 1024 <= port <= 65535 else DEFAULT_PORT
        code = data.get("code")
        self.code = code if isinstance(code, str) and len(code) == 6 and code.isdigit() else new_code()
        self.tokens = [t for t in data.get("tokens", []) if isinstance(t, str)][-MAX_TOKENS:]
        if data and code != self.code:  # keep a new code, or it would change at every start
            try:
                self.save()
            except OSError:
                log.warning("remote: could not save %s", self.path)

    def save(self) -> None:
        with self._lock:
            data = {"enabled": self.enabled, "port": self.port, "code": self.code, "tokens": self.tokens}
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            tmp.replace(self.path)

    def check_code(self, code: str) -> bool:
        return hmac.compare_digest(str(code).strip().encode(), self.code.encode())

    def issue_token(self) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self.tokens = (self.tokens + [_digest(token)])[-MAX_TOKENS:]
        self.save()
        return token

    def token_ok(self, token: str | None) -> bool:
        if not token:
            return False
        digest = _digest(token)
        return any(hmac.compare_digest(digest, known) for known in self.tokens)

    def renew_code(self) -> str:
        with self._lock:
            self.code = new_code()
            self.tokens = []  # every browser has to sign in again
        self.save()
        return self.code


class EventHub:
    """Fans the events the app pushes to its window out to every browser listening."""

    def __init__(self):
        self._lock = threading.Lock()
        self._queues: list[queue.Queue] = []

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=200)
        with self._lock:
            self._queues.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._queues:
                self._queues.remove(q)

    def publish(self, kind: str, payload) -> None:
        with self._lock:
            queues = list(self._queues)
        if not queues:
            return
        message = json.dumps({"kind": kind, "payload": payload}, ensure_ascii=False)
        for q in queues:
            try:
                q.put_nowait(message)
            except queue.Full:  # a browser that stopped reading: drop its oldest event
                try:
                    q.get_nowait()
                    q.put_nowait(message)
                except (queue.Empty, queue.Full):
                    pass

    @property
    def listeners(self) -> int:
        with self._lock:
            return len(self._queues)


class LoginLimiter:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._fails: list[tuple[float, str]] = []

    def allowed(self, address: str) -> bool:
        now = self._clock()
        with self._lock:
            self._fails = [(t, a) for t, a in self._fails if now - t < 60]
            mine = sum(1 for _, a in self._fails if a == address)
            return mine < LOGIN_LIMIT and len(self._fails) < LOGIN_LIMIT_ALL

    def failed(self, address: str) -> None:
        with self._lock:
            self._fails.append((self._clock(), address))


LOGIN_PAGE = """<!DOCTYPE html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Kitsune Pixel</title>
<style>
*{{box-sizing:border-box}}
html,body{{margin:0;height:100%;background:#0c0a10;color:#eeeaf3;font:15px/1.4 system-ui,sans-serif}}
body{{display:grid;place-items:center;padding:16px}}
form{{width:100%;max-width:340px;padding:24px;border-radius:16px;background:#15121b;border:1px solid rgba(255,255,255,.08);
display:flex;flex-direction:column;gap:14px;text-align:center}}
h1{{margin:0;font-size:20px}} p{{margin:0;color:#9089a0;font-size:13px}}
input{{height:52px;border-radius:12px;border:1px solid rgba(255,255,255,.14);background:#0c0a10;color:#eeeaf3;
font-size:28px;letter-spacing:10px;text-align:center;outline:0}}
input:focus{{border-color:#ff7a1a}}
button{{height:46px;border:0;border-radius:12px;background:#ff7a1a;color:#0c0a10;font-weight:700;font-size:15px}}
.err{{color:#ff5d7a}}
</style></head><body>
<form method="post" action="login">
<h1>Kitsune Pixel</h1>
<p>{prompt}</p>
<input name="code" inputmode="numeric" pattern="[0-9]{{6}}" maxlength="6" autocomplete="one-time-code" autofocus required>
{error}
<button type="submit">{enter}</button>
</form></body></html>"""

LOGIN_WORDS = {
    "pt-BR": {"prompt": "Digite o código de 6 números que aparece em Configurações, no app do computador.",
              "enter": "Entrar", "wrong": "Código errado.", "wait": "Muitas tentativas. Espere um minuto."},
    "en": {"prompt": "Type the 6-digit code shown in Settings, in the app on the computer.",
           "enter": "Sign in", "wrong": "Wrong code.", "wait": "Too many tries. Wait a minute."},
    "es": {"prompt": "Escribe el código de 6 números que aparece en Configuración, en la app del computador.",
           "enter": "Entrar", "wrong": "Código incorrecto.", "wait": "Demasiados intentos. Espera un minuto."},
}

# fixed types: on Windows mimetypes reads the registry, which can say text/plain for .js (and nosniff then blocks it)
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".gif": "image/gif",
         ".webp": "image/webp", ".ico": "image/x-icon", ".json": "application/json; charset=utf-8",
         ".woff2": "font/woff2", ".ttf": "font/ttf"}

REMOTE_HEAD = '<script>window.KP_REMOTE = true;</script>\n<script src="remote.js"></script>\n'


class _HttpServer(ThreadingHTTPServer):
    daemon_threads = True
    # on Windows SO_REUSEADDR would let a second program take the same port; ask for it alone instead
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, *args, **kwargs):
        self._clients: set[socket.socket] = set()
        self._clients_lock = threading.Lock()
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address) -> None:
        with self._clients_lock:
            self._clients.add(request)
        super().process_request(request, client_address)

    def shutdown_request(self, request) -> None:
        with self._clients_lock:
            self._clients.discard(request)
        super().shutdown_request(request)

    def drop_clients(self, other_machines_only: bool = False) -> None:
        """Cuts every open connection: event streams and kept-alive ones would otherwise outlive a stop."""
        with self._clients_lock:
            clients = list(self._clients)
        for client in clients:
            try:
                if other_machines_only and is_loopback(client.getpeername()[0]):
                    continue
                client.shutdown(socket.SHUT_RDWR)
            except (OSError, IndexError):
                pass

    def server_bind(self) -> None:
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address) -> None:
        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionError, TimeoutError)):  # a browser that went away
            log.debug("remote: %s dropped the connection: %s", client_address[0], error)
        else:
            log.exception("remote: request from %s failed", client_address[0])


class RemoteServer:
    def __init__(self, api, ui_dir: Path, config: RemoteConfig, events: EventHub, language=lambda: "pt-BR",
                 local_token: str | None = None):
        """With a local_token (the windowless core) the server always runs; config.enabled then only decides
        whether other machines get in."""
        self.local_token = local_token or None
        self.api = api
        self.ui_dir = Path(ui_dir).resolve()
        self.config = config
        self.events = events
        self.poll = 0.5  # seconds between looks for a stop; a request is answered at once anyway
        self.language = language
        self.limiter = LoginLimiter()
        self._server: _HttpServer | None = None
        self._thread: threading.Thread | None = None
        self.error: str | None = None
        self.port_now: int | None = None  # a port for this run only, not saved: the usual one was taken

    @property
    def port(self) -> int:
        return self.port_now or self.config.port

    @property
    def running(self) -> bool:
        return self._server is not None

    @property
    def always_on(self) -> bool:
        return self.local_token is not None

    def apply(self) -> bool:
        """Follows config.enabled: starts or stops the server, or (always on) lets other machines in or out."""
        if self.always_on:
            if not self.config.enabled and self._server is not None:
                self._server.drop_clients(other_machines_only=True)
            return self.start()
        if self.config.enabled:
            return self.start()
        self.stop()
        return True

    def start(self, host: str = "0.0.0.0") -> bool:
        if self._server is not None:
            return True
        handler = type("Handler", (_Handler,), {"remote": self})
        try:
            server = _HttpServer((host, self.port), handler)
        except OSError as error:
            self.error = str(error)
            log.warning("remote: could not listen on port %s: %s", self.port, error)
            return False
        self._server, self.error = server, None
        self._thread = threading.Thread(target=server.serve_forever, args=(self.poll,), name="remote-http", daemon=True)
        self._thread.start()
        log.info("remote: listening on %s:%s", host, self.port)
        return True

    def stop(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            server.shutdown()
            server.drop_clients()
            server.server_close()
            log.info("remote: stopped")

    def drop_clients(self) -> None:
        """Signs every browser out right away (after a new code), not at its next request. The plugin of the
        windowless core calls over HTTP too: its own connections stay, or the answer to that very call would be cut."""
        if self._server is not None:
            self._server.drop_clients(other_machines_only=self.always_on)

    def local_ok(self, token: str | None, address: str) -> bool:
        return bool(self.local_token and token and is_loopback(address)
                    and hmac.compare_digest(token.encode(), self.local_token.encode()))

    def lets_in(self, address: str) -> bool:
        """Always on, other machines get in only while the remote is on."""
        return not self.always_on or self.config.enabled or is_loopback(address)

    def urls(self) -> list[str]:
        return [f"http://{address}:{self.port}/" for address in lan_addresses()]

    def info(self, qr: bool = True) -> dict:
        urls = self.urls()
        link = f"{urls[0]}?code={self.config.code}" if urls else None
        return {"enabled": self.config.enabled, "running": self.running and (self.config.enabled or not self.always_on),
                "port": self.port, "code": self.config.code, "urls": urls, "link": link,
                "qr": qr_svg(link) if link and qr else None,
                "browsers": self.events.listeners, "error": self.error}


def qr_svg(text: str) -> str | None:
    try:
        import segno
    except ImportError:
        return None
    out = io.BytesIO()
    segno.make(text, error="m").save(out, kind="svg", scale=4, border=2, dark="#0c0a10", light="#ffffff",
                                     xmldecl=False, svgns=True, nl=False)
    return out.getvalue().decode()


class _Handler(BaseHTTPRequestHandler):
    remote: RemoteServer
    protocol_version = "HTTP/1.1"
    server_version = "KitsunePixel"

    def log_message(self, fmt, *args) -> None:  # the default writes every request to stderr
        log.debug("remote %s: " + fmt, self.client_address[0], *args)

    # ---------- helpers ----------

    def _token(self) -> str | None:
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        cookie = SimpleCookie()
        try:
            cookie.load(raw)
        except Exception:
            return None
        morsel = cookie.get(COOKIE)
        return morsel.value if morsel else None

    def _signed_in(self) -> bool:
        return self._local() or self.remote.config.token_ok(self._token())

    def _local(self) -> bool:
        """The plugin that runs the windowless core, on this machine."""
        return self.remote.local_ok(self.headers.get(TOKEN_HEADER), self.client_address[0])

    def _shut_out(self) -> bool:
        if self.remote.lets_in(self.client_address[0]):
            return False
        self.close_connection = True
        self._send(HTTPStatus.FORBIDDEN, b"the remote is off", "text/plain")
        return True

    def _send(self, status: int, body: bytes, kind: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, data) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _redirect(self, where: str, cookie: str | None = None) -> None:
        extra = {"Location": where}
        if cookie:
            extra["Set-Cookie"] = (f"{COOKIE}={cookie}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict")
        self._send(HTTPStatus.SEE_OTHER, b"", "text/plain", extra)

    def _login_page(self, error_key: str | None = None) -> None:
        lang = self.remote.language()
        words = LOGIN_WORDS.get(lang, LOGIN_WORDS["pt-BR"])
        error = f'<p class="err">{html.escape(words[error_key])}</p>' if error_key else ""
        page = LOGIN_PAGE.format(lang=html.escape(lang), prompt=html.escape(words["prompt"]),
                                 enter=html.escape(words["enter"]), error=error)
        self._send(HTTPStatus.UNAUTHORIZED if error_key else HTTPStatus.OK, page.encode(), "text/html; charset=utf-8")

    def _try_code(self, code: str) -> str | None:
        """'ok' with a new cookie set by the caller, or the error key."""
        address = self.client_address[0]
        if not self.remote.limiter.allowed(address):
            return "wait"
        if not self.remote.config.check_code(code):
            self.remote.limiter.failed(address)
            log.info("remote: wrong code from %s", address)
            return "wrong"
        log.info("remote: %s signed in", address)
        return None

    def _read_body(self) -> bytes | None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length < 0 or length > MAX_BODY:
            return None
        return self.rfile.read(length)

    # ---------- routes ----------

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        if self._shut_out():
            return
        url = urlsplit(self.path)
        path = unquote(url.path)
        if path in ("/", "/index.html"):
            code = parse_qs(url.query).get("code", [None])[0]
            if code is not None and not self._signed_in():
                error = self._try_code(code)
                if error:
                    return self._login_page(error)
                return self._redirect("/", self.remote.config.issue_token())
            if code is not None:
                return self._redirect("/")
            if not self._signed_in():
                return self._login_page()
            return self._index()
        if not self._signed_in():
            return self._send(HTTPStatus.UNAUTHORIZED, b"sign in first", "text/plain")
        if path == "/events":
            if self.command == "HEAD":
                return self._send(HTTPStatus.METHOD_NOT_ALLOWED, b"", "text/plain")
            return self._events()
        return self._static(path)

    def do_POST(self) -> None:
        path = unquote(urlsplit(self.path).path)
        # read the whole body first: on a kept-alive connection, unread bytes would be taken for the next request
        body = self._read_body()
        if body is None:
            self.close_connection = True
            return self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "too large"})
        if self._shut_out():
            return
        if path == "/login":
            code = parse_qs(body.decode("utf-8", "replace")).get("code", [""])[0]
            error = self._try_code(code)
            if error:
                return self._login_page(error)
            return self._redirect("/", self.remote.config.issue_token())
        if not path.startswith("/api/"):
            return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
        if self.headers.get("X-KP") != "1":
            return self._send(HTTPStatus.FORBIDDEN, b"missing header", "text/plain")
        if not self._signed_in():
            return self._json(HTTPStatus.UNAUTHORIZED, {"error": "sign in first"})
        self._call(path[len("/api/"):], body)

    def _call(self, name: str, body: bytes) -> None:
        method = getattr(self.remote.api, name, None) if name.isidentifier() else None
        blocked = LOCAL_BLOCKED if self._local() else BLOCKED
        if name.startswith("_") or name in blocked or not callable(method):
            return self._json(HTTPStatus.NOT_FOUND, {"error": f"unknown call {name}"})
        try:
            args = json.loads(body or b"[]")
            if not isinstance(args, list):
                raise ValueError
        except ValueError:
            return self._json(HTTPStatus.BAD_REQUEST, {"error": "arguments must be a JSON list"})
        _calling.client = "browser:" + "".join(ch for ch in (self.headers.get("X-KP-Client") or "")[:40]
                                              if ch.isalnum())
        try:
            result = method(*args)
        except TypeError as error:
            return self._json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        except Exception as error:  # the API's own messages, already written for the user
            return self._json(HTTPStatus.BAD_REQUEST, {"error": str(error) or type(error).__name__})
        finally:
            _calling.client = None
        try:
            self._json(HTTPStatus.OK, {"result": result})
        except (TypeError, ValueError):
            log.exception("remote: %s returned something that is not JSON", name)
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "bad result"})

    def _index(self) -> None:
        try:
            page = (self.remote.ui_dir / "index.html").read_text(encoding="utf-8")
        except OSError:
            return self._send(HTTPStatus.NOT_FOUND, b"no interface", "text/plain")
        page = page.replace("<link rel=\"stylesheet\"", REMOTE_HEAD + "<link rel=\"stylesheet\"", 1)
        self._send(HTTPStatus.OK, page.encode(), "text/html; charset=utf-8")

    def _static(self, path: str) -> None:
        target = (self.remote.ui_dir / path.lstrip("/")).resolve()
        if self.remote.ui_dir not in target.parents or not target.is_file():
            return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
        kind = TYPES.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self._send(HTTPStatus.OK, target.read_bytes(), kind)

    def _events(self) -> None:
        q = self.remote.events.subscribe()
        try:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self.wfile.write(b"retry: 3000\n\n")
            self.wfile.flush()
            while self.remote.running:
                try:
                    message = q.get(timeout=15)
                    chunk = "".join(f"data: {line}\n" for line in message.split("\n")) + "\n"
                    self.wfile.write(chunk.encode())
                except queue.Empty:
                    self.wfile.write(b": keep-alive\n\n")  # also finds out when the browser has gone
                self.wfile.flush()
        except (OSError, ValueError):
            pass
        finally:
            self.remote.events.unsubscribe(q)
