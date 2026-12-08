import asyncio

import pytest

from idotmatrix.modules.gif import GifModule

from app.device import DeviceError, DeviceService


class FakeGif:
    def __init__(self):
        self.sent = []
        self._real = GifModule.__new__(GifModule)

    def create_gif_data_packets(self, **kwargs):
        return self._real.create_gif_data_packets(**kwargs)

    async def _send_packets(self, packets, response, wait_for_ack, progress=None):
        self.sent.append(packets)
        if progress:
            progress(len(packets), len(packets))


class FakeInfo:
    firmware_version = "4.15"
    password_protected = False
    switch_status = 1


class FakeScreen:
    value = (32, 32)


class FakeClient:
    def __init__(self, mac_address=None, install_signal_handlers=True, fail=False):
        self.mac_address = mac_address
        self.gif = FakeGif()
        self.common = self
        self.screen_size = FakeScreen()
        self.listeners = []
        self.fail = fail
        self.brightness = None

    def add_connection_listener(self, listener):
        self.listeners.append(listener)

    async def connect(self):
        if self.fail:
            raise TimeoutError()

    async def get_device_info(self):
        return FakeInfo()

    async def set_brightness(self, percent):
        self.brightness = percent

    def set_auto_reconnect(self, value):
        pass

    def set_heartbeat(self, value):
        pass

    async def disconnect(self):
        pass


@pytest.fixture
def service():
    events = []
    created = []

    def factory(**kwargs):
        client = FakeClient(**kwargs)
        created.append(client)
        return client

    svc = DeviceService(lambda kind, payload: events.append((kind, payload)), client_factory=factory)
    svc.events, svc.created = events, created
    yield svc
    svc.shutdown()


def test_connect_reports_size(service):
    snap = service.run(service.connect("AA:BB", "IDM-X"))
    assert snap["state"] == "connected"
    assert snap["info"]["width"] == 32
    assert [e[1]["state"] for e in service.events if e[0] == "device"] == ["connecting", "connected"]


def test_upload_header_slot_and_time(service):
    service.run(service.connect("AA:BB"))
    gif = b"GIF89a" + bytes(5000)
    service.run(service.upload(gif, 3, 30))
    packets = service.created[0].gif.sent[0]
    header = bytes(packets[0][0][:16])
    assert header[15] == 3
    assert int.from_bytes(header[13:15], "little") == 30
    assert len(packets) == 2  # 5006 bytes in 4096 byte chunks

    service.run(service.upload(gif, None))
    header = bytes(service.created[0].gif.sent[1][0][0][:16])
    assert header[15] == 13  # show now


def test_commands_need_connection(service):
    with pytest.raises(DeviceError):
        service.run(service.set_brightness(50))
    with pytest.raises(DeviceError):
        service.run(service.upload(b"GIF89a", 0))


def test_brightness_is_clamped(service):
    service.run(service.connect("AA:BB"))
    service.run(service.set_brightness(500))
    assert service.created[0].brightness == 100


def test_failed_connect_explains(service):
    service._client_factory = lambda **kw: FakeClient(fail=True, **kw)
    with pytest.raises(DeviceError, match="app iDotMatrix do celular"):
        service.run(service.connect("AA:BB"))
    assert service.state == "disconnected"


def test_invalid_slot(service):
    service.run(service.connect("AA:BB"))
    with pytest.raises(DeviceError):
        service.run(service.upload(b"GIF89a", 12))
