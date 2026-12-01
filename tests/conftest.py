import io
import shutil
import subprocess
from pathlib import Path

import pytest

from dielify.yt_adapter import TrackInfo


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Every test gets its own app-data folder; never touches the real one."""
    monkeypatch.setenv("DIELIFY_HOME", str(tmp_path / "appdata"))
    monkeypatch.delenv("DIELIFY_INSECURE_DEV_STORE", raising=False)
    from dielify import custom_api, kids, kids_home
    custom_api._feeds.clear()
    kids._pending.clear()  # in-memory state from other tests
    kids_home.forget()
    from dielify import artwork, playlist_api
    artwork.forget_cache()  # cover colours of another test's database
    playlist_api._grid_colours.clear()
    from dielify import smart  # "Liked songs" is made for everyone; tests that count playlists don't expect it
    monkeypatch.setattr(smart, "ensure_liked", lambda profile: None)
    from dielify import watch  # tests scan by hand; test_watch.py runs a watcher of its own
    monkeypatch.setattr(watch, "ENABLED", False)
    from dielify import ratelimit
    ratelimit.limiter.reset()   # per-device limits (1.0.14) start fresh in every test
    from dielify import bookseries   # Audible's series lists are on the internet: unknown in tests
    monkeypatch.setattr(bookseries, "_members", lambda asins, name: None)
    from dielify import radio   # the radio directory is on the internet: an empty pretend one (test_radio.py has its own)
    radio._lists.clear()
    radio._on_air.clear()
    monkeypatch.setattr(radio, "_get", lambda path, params=None, http=None: [])
    monkeypatch.setattr(radio, "count_play", lambda station_id, http=None: None)
    yield tmp_path / "appdata"
    _wait_for_background_jobs()


ONE_OFF = ("dielify-blend", "dielify-discovery-now", "dielify-feed-refresh", "dielify-deps-update",
           "dielify-deps-test", "dielify-deps-back", "dielify-tv-update-now")


def _wait_for_background_jobs(limit_s: float = 10.0) -> None:
    """One-off background jobs a test started (Blend rebuild, a feed refresh...) and workers that were told
    to stop may still be running after the test. They find the database through DIELIFY_HOME, so they'd
    write into the NEXT test's fresh database (seen 29 Nov: a new install already had "josh" in it).
    Wait for them to end before the next test starts."""
    import threading
    import time
    end = time.monotonic() + limit_s
    while time.monotonic() < end:
        busy = [t for t in threading.enumerate() if t.is_alive() and (t.name in ONE_OFF or _told_to_stop(t))]
        if not busy:
            return
        time.sleep(0.05)
def _told_to_stop(t) -> bool:
    """A worker thread whose owner set its stop event (Worker._stop) but that hasn't ended yet."""
    target = getattr(t, "_target", None)
    owner = getattr(target, "__self__", None)
    stop = getattr(owner, "_stop", None)
    return bool(stop is not None and hasattr(stop, "is_set") and stop.is_set())


needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg not installed")


def make_audio(dest: Path, codec: str, seconds: int = 3) -> Path:
    """Generate a real audio file shaped like YouTube's (AAC .m4a or Opus .webm)."""
    if codec == "aac":
        out, args = dest / "abc123.m4a", ["-c:a", "aac", "-b:a", "128k"]
    else:
        out, args = dest / "abc123.opus", ["-c:a", "libopus", "-b:a", "96k"]
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"sine=frequency=440:duration={seconds}", *args, str(out)], check=True)
    return out


def make_image(w: int, h: int) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 40, 60)).save(buf, format="PNG")
    return buf.getvalue()


class FakeAdapter:
    """Stands in for YTMusicAdapter: same interface, no network."""

    def __init__(self, info: TrackInfo, codec: str = "aac", cover=(1200, 1200)):
        self.info, self.codec, self.cover = info, codec, cover
        self.fetches = 0

    def get_track(self, video_id):
        return self.info

    def fetch_cover(self, url):
        return make_image(*self.cover) if self.cover else None

    def fetch_audio(self, video_id, dest_dir, quality, preferred_format, progress=None):
        self.fetches += 1
        if progress:
            progress({"status": "finished"})
        return make_audio(Path(dest_dir), self.codec)


@pytest.fixture
def sample_info():
    return TrackInfo(video_id="abc123", title="Under: Pressure?", artists=["Queen", "David Bowie"],
                     album="Hot Space", album_artist="Queen", track_number=11,
                     track_total=11, year="1982", duration_s=248,
                     cover_url="https://lh3.googleusercontent.com/x=w120-h120-l90-rj")
