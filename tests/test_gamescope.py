import socket
import struct
import sys
import threading
import time

import pytest

from app import gamescope, telemetry

unix_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="gamescope's socket is a Unix one")


def test_rate_and_message():
    assert gamescope.rate([]) is None and gamescope.rate([0]) is None
    assert gamescope.rate([16_666_667] * 30) == 60
    assert gamescope.rate([11_111_111, 22_222_222]) == 60
    assert gamescope.string("abc") == struct.pack("=I", 4) + b"abc\0"
    assert gamescope.message(4, 6, b"1234") == struct.pack("=II", 4, 12 << 16 | 6) + b"1234"


def test_the_steam_app_of_a_process(tmp_path):
    def environ(pid, data):
        (tmp_path / str(pid)).mkdir()
        (tmp_path / str(pid) / "environ").write_bytes(data)
        return gamescope.steam_app_id(pid, tmp_path)

    assert environ(1, b"A=1\0SteamGameId=1145350\0") == 1145350
    shortcut = 2_789_567_361
    assert environ(2, b"SteamGameId=%d\0" % (shortcut << 32 | 0x02000000)) == shortcut
    assert environ(3, b"SteamGameId=0\0") is None and environ(4, b"SteamGameId=x\0") is None
    assert gamescope.steam_app_id(5, tmp_path) is None


def wait_for(check, seconds=3.0):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.01)
    return check()


def test_the_count_runs_only_while_someone_asks(monkeypatch):
    monkeypatch.setattr(gamescope, "REST_SECONDS", 0.01)
    monkeypatch.setattr(gamescope, "RETRY_SECONDS", 0.01)

    class FakeLink:
        closed = False

        def frame_times(self, app):
            if app == 7:
                raise OSError("gone")
            return [1e9 / app] * 10 if app != 5 else []

        def close(self):
            self.closed = True

    links = []

    def connect():
        links.append(FakeLink())
        return links[-1]

    rate = gamescope.FrameRate(connect)
    assert rate.fps(60) is None  # the first answer takes a moment
    assert wait_for(lambda: rate.fps(60) == 60)
    assert rate.fps(45) is None  # another game: the old number is not its own
    assert wait_for(lambda: rate.fps(45) == 45) and len(links) == 1
    assert wait_for(lambda: rate.fps(5) is None)  # it draws nothing
    rate.fps(7)
    assert wait_for(lambda: len(links) > 2)  # a broken link is made again
    rate.stop()
    assert wait_for(lambda: rate._thread is None) and wait_for(lambda: links[-1].closed)
    assert wait_for(lambda: rate.fps(60) == 60)
    rate.stop()


def test_without_gamescope_there_is_no_fps(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.delenv("GAMESCOPE_WAYLAND_DISPLAY", raising=False)
    assert gamescope.sockets() == [] and gamescope.FrameRate._open() is None
    (tmp_path / "gamescope-0").touch()
    (tmp_path / "gamescope-0.lock").touch()
    assert gamescope.sockets() == [str(tmp_path / "gamescope-0")]


def test_the_game_is_asked_about_by_its_app(monkeypatch):
    asked = []

    class Rate:
        available = True

        def fps(self, app):
            asked.append(app)
            return 58

        def stop(self):
            asked.append("stop")

    sensors = telemetry.Telemetry(presentmon=telemetry.PresentMon(None))
    sensors._gamescope = Rate()
    monkeypatch.setattr(gamescope, "steam_app_id", lambda pid: {42: 480}.get(pid))
    assert sensors.read()["fps"] is None and asked == []
    assert sensors.read(None, 1145350)["fps"] == 58
    assert sensors.read(42)["fps"] == 58
    sensors.read(43)
    sensors.stop_fps()
    assert asked == [1145350, 480, "stop"] and sensors.last["sources"]["gamescope"]


@unix_only
def test_the_question_and_the_answers_on_a_made_up_gamescope(tmp_path):
    path = str(tmp_path / "gamescope-0")
    server = socket.socket(socket.AF_UNIX)
    server.bind(path)
    server.listen()
    got = []

    def number(*values):
        return struct.pack(f"={len(values)}I", *values)

    def serve():
        peer, _ = server.accept()
        buffer = b""
        while data := peer.recv(4096):
            buffer += data
            while len(buffer) >= 8 and len(buffer) >= (size := struct.unpack_from("=I", buffer, 4)[0] >> 16):
                target, head = struct.unpack_from("=II", buffer)
                body, buffer = buffer[8:size], buffer[size:]
                got.append((target, head & 0xffff))
                if (target, head & 0xffff) == (1, 0):
                    for name, (interface, version) in enumerate((("wl_shm", 2), ("gamescope_control", 7)), 1):
                        peer.sendall(gamescope.message(2, 0, number(name) + gamescope.string(interface)
                                                       + number(version)))
                    peer.sendall(gamescope.message(3, 0, number(1)))
                elif target == 2:
                    assert body == number(2) + gamescope.string("gamescope_control") + number(6, 4)
                    peer.sendall(gamescope.message(4, 0, number(7, 1, 0)))  # its features come first
                elif target == 4:
                    time.sleep(0.005)
                    try:
                        peer.sendall(gamescope.message(4, 3, body + number(22_222_222, 0)))
                    except OSError:  # the count is over
                        return

    threading.Thread(target=serve, daemon=True).start()
    link = gamescope.Link(path)
    times = link.frame_times(480, 0.2)
    link.close()
    assert len(times) > 3 and gamescope.rate(times) == 45
    assert {opcode for target, opcode in got if target == 4} == {6}  # it only ever asks for the frame times
