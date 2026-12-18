import pytest

from app import nowplaying


@pytest.fixture(autouse=True)
def no_real_media(monkeypatch):
    """Tests never read what the machine running them plays: a song on the developer's PC put headphones on the
    characters halfway through a test, and the screen was sent again."""
    start = nowplaying.NowPlaying._start
    monkeypatch.setattr(nowplaying.NowPlaying, "_start", lambda self: start(self) if self._reader else None)
