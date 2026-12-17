import http.client
import json
import socket
import threading
import time

import pytest

from app import remote


class FakeApi:
    def __init__(self):
        self.calls = []

    def get_state(self):
        return {"ok": True}

    def add(self, a, b):
        self.calls.append(("add", a, b))
        return a + b

    def fails(self):
        raise RuntimeError("Não deu")

    def set_steam_game(self, game=None):
        self.calls.append(("set_steam_game", game))
        return {"game": None}

    def quit_app(self):
        self.calls.append(("quit_app",))

    def _secret(self):
        self.calls.append(("_secret",))


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def ui(tmp_path):
    folder = tmp_path / "ui"
    folder.mkdir()
    (folder / "index.html").write_text('<html><head><link rel="stylesheet" href="style.css"></head></html>',
                                       encoding="utf-8")
    (folder / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")
    return folder


@pytest.fixture
def server(tmp_path, ui):
    config = remote.RemoteConfig(tmp_path)
    config.port = free_port()
    hub = remote.EventHub()
    api = FakeApi()
    srv = remote.RemoteServer(api, ui, config, hub)
    assert srv.start(host="127.0.0.1")
    yield srv
    srv.stop()


def request(srv, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", srv.config.port, timeout=5)
    conn.request(method, path, body=body, headers=headers or {})
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response, data


def sign_in(srv):
    response, _ = request(srv, "POST", "/login", body=f"code={srv.config.code}",
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert response.status == 303
    cookie = response.getheader("Set-Cookie")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    return cookie.split(";", 1)[0]


def call(srv, cookie, name, args=(), header=True):
    headers = {"Cookie": cookie, "Content-Type": "application/json"}
    if header:
        headers["X-KP"] = "1"
    response, data = request(srv, "POST", f"/api/{name}", body=json.dumps(list(args)), headers=headers)
    return response.status, json.loads(data) if data.startswith(b"{") else data


def test_config_defaults_and_persistence(tmp_path):
    config = remote.RemoteConfig(tmp_path)
    assert not config.enabled
    assert config.port == remote.DEFAULT_PORT
    assert len(config.code) == 6 and config.code.isdigit()
    token = config.issue_token()
    again = remote.RemoteConfig(tmp_path)
    assert again.code == config.code
    assert again.token_ok(token)
    assert token not in (tmp_path / "remote.json").read_text(encoding="utf-8")  # only the hash is kept
    assert not again.token_ok("other") and not again.token_ok(None)


def test_bad_config_values_are_replaced(tmp_path):
    (tmp_path / "remote.json").write_text(json.dumps({"port": 80, "code": "12ab", "tokens": [1, "x"]}),
                                          encoding="utf-8")
    config = remote.RemoteConfig(tmp_path)
    assert config.port == remote.DEFAULT_PORT
    assert config.code.isdigit() and len(config.code) == 6
    assert config.tokens == ["x"]
    assert remote.RemoteConfig(tmp_path).code == config.code  # the new code was kept


def test_no_file_until_the_remote_is_used(tmp_path):
    remote.RemoteConfig(tmp_path)
    assert not (tmp_path / "remote.json").exists()


def test_new_code_signs_everyone_out(tmp_path):
    config = remote.RemoteConfig(tmp_path)
    token = config.issue_token()
    old = config.code
    for _ in range(5):  # a new code is random, it could repeat once in a million
        if config.renew_code() != old:
            break
    assert config.code != old
    assert not config.token_ok(token)


def test_tokens_are_capped(tmp_path):
    config = remote.RemoteConfig(tmp_path)
    first = config.issue_token()
    for _ in range(remote.MAX_TOKENS):
        config.issue_token()
    assert len(config.tokens) == remote.MAX_TOKENS
    assert not config.token_ok(first)


def test_login_limiter():
    now = [0.0]
    limiter = remote.LoginLimiter(clock=lambda: now[0])
    for _ in range(remote.LOGIN_LIMIT):
        assert limiter.allowed("a")
        limiter.failed("a")
    assert not limiter.allowed("a")
    assert limiter.allowed("b")
    now[0] = 61
    assert limiter.allowed("a")
    for i in range(remote.LOGIN_LIMIT_ALL):
        limiter.failed(f"x{i}")
    assert not limiter.allowed("fresh")


def test_event_hub_drops_oldest_when_full():
    hub = remote.EventHub()
    q = hub.subscribe()
    assert hub.listeners == 1
    for i in range(250):
        hub.publish("tick", i)
    assert q.qsize() == 200
    assert json.loads(q.get_nowait())["payload"] == 50
    hub.unsubscribe(q)
    assert hub.listeners == 0
    hub.publish("tick", 1)  # nobody listening: nothing to do


def test_index_asks_for_the_code(server):
    response, data = request(server, "GET", "/")
    assert response.status == 200
    assert b'name="code"' in data
    response, _ = request(server, "GET", "/app.js")
    assert response.status == 401


def test_wrong_code_is_refused_and_limited(server):
    for _ in range(remote.LOGIN_LIMIT):
        response, data = request(server, "POST", "/login", body="code=000000x",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
        assert response.status == 401
        assert response.getheader("Set-Cookie") is None
    response, data = request(server, "POST", "/login", body=f"code={server.config.code}",
                             headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert response.status == 401  # even the right code waits now
    assert "Espere".encode() in data


def test_code_in_the_link_signs_in(server):
    response, _ = request(server, "GET", f"/?code={server.config.code}")
    assert response.status == 303
    assert response.getheader("Location") == "/"
    cookie = response.getheader("Set-Cookie").split(";", 1)[0]
    response, data = request(server, "GET", "/", headers={"Cookie": cookie})
    assert response.status == 200
    assert b"window.KP_REMOTE = true" in data
    assert data.index(b"remote.js") < data.index(b"style.css")


def test_static_files_stay_in_the_ui_folder(server):
    cookie = sign_in(server)
    response, data = request(server, "GET", "/app.js", headers={"Cookie": cookie})
    assert response.status == 200 and data == b"console.log(1)"
    assert response.getheader("Content-Type").startswith("text/javascript")
    assert response.getheader("X-Content-Type-Options") == "nosniff"
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%5csecret.txt", "/missing.js"):
        response, data = request(server, "GET", path, headers={"Cookie": cookie})
        assert response.status == 404, path
        assert b"nope" not in data


def test_api_calls(server):
    cookie = sign_in(server)
    assert call(server, cookie, "add", [2, 3]) == (200, {"result": 5})
    assert call(server, cookie, "get_state") == (200, {"result": {"ok": True}})
    assert call(server, cookie, "fails") == (400, {"error": "Não deu"})
    status, body = call(server, cookie, "add", [1])
    assert status == 400 and "error" in body


def test_api_refuses_without_header_cookie_or_for_blocked_names(server):
    cookie = sign_in(server)
    status, _ = call(server, cookie, "add", [1, 2], header=False)
    assert status == 403
    status, _ = call(server, "kp_remote=wrong", "add", [1, 2])
    assert status == 401
    for name in ("quit_app", "_secret", "__init__", "nothing", "a.b"):
        status, _ = call(server, cookie, name)
        assert status == 404, name
    assert server.api.calls == []


def test_api_wants_a_list(server):
    cookie = sign_in(server)
    response, data = request(server, "POST", "/api/get_state", body='{"a": 1}',
                             headers={"Cookie": cookie, "X-KP": "1"})
    assert response.status == 400


def test_events_reach_the_browser(server):
    cookie = sign_in(server)
    conn = http.client.HTTPConnection("127.0.0.1", server.config.port, timeout=5)
    conn.request("GET", "/events", headers={"Cookie": cookie})
    response = conn.getresponse()
    assert response.status == 200
    assert response.getheader("Content-Type").startswith("text/event-stream")
    assert response.fp.readline() == b"retry: 3000\n"
    deadline = time.monotonic() + 3
    while server.events.listeners == 0 and time.monotonic() < deadline:
        time.sleep(0.02)
    server.events.publish("device", {"state": "connected"})
    response.fp.readline()  # the blank line after retry
    line = response.fp.readline()
    assert json.loads(line[len(b"data: "):]) == {"kind": "device", "payload": {"state": "connected"}}
    conn.close()


def test_info_and_qr(server):
    info = server.info()
    assert info["running"] and info["code"] == server.config.code
    assert info["link"].endswith(f":{server.config.port}/?code={server.config.code}")
    assert info["qr"] is None or info["qr"].startswith("<svg")
    assert remote.qr_svg("http://x/").startswith("<svg")


def test_port_in_use_is_reported(tmp_path, ui, server):
    (tmp_path / "other").mkdir()
    config = remote.RemoteConfig(tmp_path / "other")
    config.port = server.config.port
    second = remote.RemoteServer(FakeApi(), ui, config, remote.EventHub())
    if second.start(host="127.0.0.1"):  # some systems let two sockets share a port
        second.stop()
        pytest.skip("this system allows sharing the port")
    assert second.error and not second.running


def test_stop_ends_the_server(tmp_path, ui):
    config = remote.RemoteConfig(tmp_path)
    config.port = free_port()
    srv = remote.RemoteServer(FakeApi(), ui, config, remote.EventHub())
    assert srv.start(host="127.0.0.1")
    srv.stop()
    assert not srv.running
    with pytest.raises(OSError):
        request(srv, "GET", "/")


def test_api_remote_side(tmp_path):
    """The Api methods the remote page uses in place of the desktop dialogs."""
    import base64
    import io

    from PIL import Image

    from app import samples
    from app.api import Api
    from app.library import Library
    from tests.test_library_api import FakeDevice

    library = Library(tmp_path)
    api = Api(library, device_factory=FakeDevice)
    name, build = samples.STARTERS[0]
    item = api.import_data(name + ".gif", base64.b64encode(build()).decode())
    exported = api.export_data(item["id"], 2)
    assert exported["name"].endswith(" x2.gif")
    gif = base64.b64decode(exported["data"])
    with Image.open(io.BytesIO(gif)) as picture:
        assert picture.format == "GIF" and picture.width == 64

    png = io.BytesIO()
    Image.new("RGBA", (40, 40), (255, 122, 26, 255)).save(png, "PNG")
    api.set_mascot_data("data:image/png;base64," + base64.b64encode(png.getvalue()).decode())
    assert (tmp_path / "mascot.png").exists()
    with pytest.raises(Exception, match="imagem"):
        api.set_mascot_data(base64.b64encode(b"not a picture").decode())

    with pytest.raises(Exception, match="navegador"):
        api.remote_info()
    assert remote.BLOCKED >= {"remote_info", "set_remote", "new_remote_code", "import_files", "export_item"}


def test_refused_call_keeps_the_connection_usable(server):
    cookie = sign_in(server)
    conn = http.client.HTTPConnection("127.0.0.1", server.config.port, timeout=5)
    headers = {"Cookie": cookie, "X-KP": "1"}
    conn.request("POST", "/api/quit_app", body="[1, 2, 3]", headers=headers)
    first = conn.getresponse()
    first.read()
    conn.request("POST", "/api/add", body="[4, 5]", headers=headers)
    second = conn.getresponse()
    assert (first.status, second.status) == (404, 200)
    assert json.loads(second.read()) == {"result": 9}
    conn.close()


def test_library_changes_are_shared_once(tmp_path):
    import base64

    from app import api as api_module
    from app import samples
    from app.api import Api
    from app.library import Library
    from tests.test_library_api import FakeDevice

    api = Api(Library(tmp_path), device_factory=FakeDevice)
    listener = api._events.subscribe()
    name, build = samples.STARTERS[0]
    item = api.import_data(name + ".gif", base64.b64encode(build()).decode())
    for n in range(5):  # like a slider drag
        api.rename_item(item["id"], f"Fox {n}")
    message = json.loads(listener.get(timeout=api_module.SHARE_DELAY + 2))
    assert message["kind"] == "shared"
    assert message["payload"]["origin"] == "app"
    assert [i["name"] for i in message["payload"]["items"]] == ["Fox 4"]
    time.sleep(api_module.SHARE_DELAY + 0.2)
    assert listener.empty()


def test_caller_names_the_browser(server):
    seen = []
    server.api.who = lambda: seen.append(remote.caller()) or "ok"
    cookie = sign_in(server)
    response, _ = request(server, "POST", "/api/who", body="[]",
                          headers={"Cookie": cookie, "X-KP": "1", "X-KP-Client": "abc123<>"})
    assert response.status == 200
    assert seen == ["browser:abc123"]
    assert remote.caller() is None


def test_stop_cuts_open_connections(tmp_path, ui):
    config = remote.RemoteConfig(tmp_path)
    config.port = free_port()
    srv = remote.RemoteServer(FakeApi(), ui, config, remote.EventHub())
    assert srv.start(host="127.0.0.1")
    cookie = sign_in(srv)
    stream = http.client.HTTPConnection("127.0.0.1", config.port, timeout=5)
    stream.request("GET", "/events", headers={"Cookie": cookie})
    events = stream.getresponse()
    assert events.fp.readline() == b"retry: 3000\n"
    kept = http.client.HTTPConnection("127.0.0.1", config.port, timeout=5)
    kept.request("POST", "/api/add", body="[1, 1]", headers={"Cookie": cookie, "X-KP": "1"})
    assert json.loads(kept.getresponse().read()) == {"result": 2}
    started = time.monotonic()
    srv.stop()
    events.fp.readline()  # the blank line after retry
    assert events.fp.readline() == b""  # closed, not waiting for the next keep-alive
    assert time.monotonic() - started < 3
    with pytest.raises((OSError, http.client.HTTPException)):
        kept.request("POST", "/api/add", body="[1, 1]", headers={"Cookie": cookie, "X-KP": "1"})
        kept.getresponse().read()
    stream.close()
    kept.close()


# ---------- the windowless core (Decky plugin) ----------

@pytest.fixture
def core_server(tmp_path, ui):
    config = remote.RemoteConfig(tmp_path)
    config.port = free_port()
    api = FakeApi()
    api.remote_info = lambda: {"code": config.code}
    srv = remote.RemoteServer(api, ui, config, remote.EventHub(), local_token="t" * 32)
    assert srv.start(host="127.0.0.1")
    yield srv
    srv.stop()


def local_call(srv, name, args=(), token="t" * 32):
    headers = {"Content-Type": "application/json", "X-KP": "1", remote.TOKEN_HEADER: token}
    response, data = request(srv, "POST", f"/api/{name}", body=json.dumps(list(args)), headers=headers)
    return response.status, json.loads(data) if data.startswith(b"{") else data


def test_plugin_token_signs_in_and_may_manage_the_remote(core_server):
    assert local_call(core_server, "add", [2, 3]) == (200, {"result": 5})
    assert local_call(core_server, "remote_info")[0] == 200  # the plugin manages the remote
    assert local_call(core_server, "quit_app")[0] == 404  # but still opens no windows and does not quit
    assert local_call(core_server, "add", [1, 1], token="t" * 31)[0] == 401
    response, _ = request(core_server, "GET", "/app.js", headers={remote.TOKEN_HEADER: "t" * 32})
    assert response.status == 200


def test_browsers_still_cannot_manage_the_remote_of_the_core(core_server):
    cookie = sign_in(core_server)
    assert call(core_server, cookie, "remote_info")[0] == 404


def test_only_the_plugin_says_what_steam_runs(core_server):
    assert local_call(core_server, "set_steam_game", [{"appid": 10, "name": "Game"}])[0] == 200
    cookie = sign_in(core_server)
    assert call(core_server, cookie, "set_steam_game", [None])[0] == 404


def test_core_server_stays_up_and_lets_other_machines_in_only_when_on(core_server):
    core_server.config.enabled = False
    assert core_server.apply() and core_server.running  # always on: the plugin needs it
    assert core_server.lets_in("127.0.0.1") and core_server.lets_in("::1")
    assert not core_server.lets_in("192.168.0.20")
    assert not core_server.info(qr=False)["running"]
    core_server.config.enabled = True
    assert core_server.apply() and core_server.lets_in("192.168.0.20")
    assert core_server.info(qr=False)["running"]


def test_token_counts_from_this_machine_only(core_server):
    assert core_server.local_ok("t" * 32, "127.0.0.1")
    assert not core_server.local_ok("t" * 32, "192.168.0.20")
    assert not core_server.local_ok(None, "127.0.0.1")


def test_without_token_the_server_follows_the_setting(server):
    assert not server.always_on and server.lets_in("192.168.0.20")
    server.config.enabled = False
    assert server.apply() and not server.running


def test_new_code_keeps_the_plugin_connection(core_server):
    conn = http.client.HTTPConnection("127.0.0.1", core_server.config.port, timeout=5)
    headers = {"Content-Type": "application/json", "X-KP": "1", remote.TOKEN_HEADER: "t" * 32}
    conn.request("POST", "/api/add", body="[1, 2]", headers=headers)
    assert json.loads(conn.getresponse().read()) == {"result": 3}
    core_server.drop_clients()  # what a new code does
    conn.request("POST", "/api/add", body="[2, 2]", headers=headers)  # same kept-alive connection
    assert json.loads(conn.getresponse().read()) == {"result": 4}
    conn.close()


def test_quick_state_is_small(tmp_path):
    from app.api import Api
    from app.library import Library
    from tests.test_library_api import FakeDevice
    api = Api(Library(tmp_path), device_factory=FakeDevice)
    state = api.quick_state()
    assert set(state) >= {"device", "saved", "brightness", "weatherPlace", "language", "gamer", "live", "playlist",
                          "remote"}
    assert state["weatherPlace"] is None and state["brightness"] is None
    assert state["remote"] is None and "items" not in state
    json.dumps(state)


def test_a_port_for_this_run_is_not_saved(tmp_path):
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "index.html").write_text("<head></head>", encoding="utf-8")
    config = remote.RemoteConfig(tmp_path)
    srv = remote.RemoteServer(FakeApi(), ui, config, remote.EventHub(), local_token="t" * 32)
    srv.port_now = free_port()
    assert srv.start()
    try:
        info = srv.info()
        assert info["port"] == srv.port_now and info["urls"][0].endswith(f":{srv.port_now}/")
        config.save()
        assert remote.RemoteConfig(tmp_path).port == remote.DEFAULT_PORT
    finally:
        srv.stop()
