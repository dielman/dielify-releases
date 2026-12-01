"""Live radio (radio.py, radio_api.py): stations from radio-browser.info played through the PC, what's on air,
"save this song", favourites, and kids hearing only the stations a parent picked. No network: the directory, the
stations and YouTube are pretend."""

import io
import json

import pytest

from dielify import auth, radio, settings
from test_api import FakeDownloader, login, make_client, setup, wait_done  # noqa: F401

ROWS = [
    {"stationuuid": "11111111-aaaa", "name": "Test FM", "url_resolved": "https://radio.example/test.mp3",
     "favicon": "https://radio.example/logo.png", "tags": "pop,hits", "country": "Australia", "countrycode": "AU",
     "codec": "MP3", "bitrate": 128, "hls": 0, "lastcheckok": 1},
    {"stationuuid": "22222222-bbbb", "name": "ABC triple j (NSW)", "url_resolved": "https://abc.example/tj.m3u8",
     "favicon": "http://insecure.example/x.png", "tags": "", "countrycode": "AU", "hls": 1, "lastcheckok": 1},
    {"stationuuid": "33333333-cccc", "name": "Broken FM", "url_resolved": "https://x.example/", "lastcheckok": 0},
]


class Raw:
    def __init__(self, data: bytes):
        self.buf = io.BytesIO(data)

    def read(self, n=-1, decode_content=False):
        return self.buf.read(n)


class Resp:
    def __init__(self, data: bytes, headers: dict, status=200):
        self.raw, self.headers, self.status_code, self.url, self.closed = Raw(data), headers, status, "", False

    def close(self):
        self.closed = True

    def iter_content(self, n):
        while True:
            c = self.raw.read(n)
            if not c:
                return
            yield c

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def icy(chunks: list[bytes], titles: list[str], metaint=8) -> bytes:
    out = b""
    for c, t in zip(chunks, titles):
        assert len(c) == metaint
        meta = f"StreamTitle='{t}';".encode() if t else b""
        n = (len(meta) + 15) // 16
        out += c + bytes([n]) + meta.ljust(n * 16, b"\0")
    return out


@pytest.fixture(autouse=True)
def directory(monkeypatch):
    radio._lists.clear()
    radio._on_air.clear()
    calls = []

    def get(path, params=None, http=None):
        calls.append((path, params))
        if path == "stations/search":
            name = (params or {}).get("name", "").lower()
            return [r for r in ROWS if name in r["name"].lower()]
        if path == "stations/byuuid":
            return [r for r in ROWS if r["stationuuid"] == params["uuids"]]
        return {}
    monkeypatch.setattr(radio, "_get", get)
    monkeypatch.setattr(radio, "home_country", lambda: "AU")
    monkeypatch.setattr(radio, "count_play", lambda station_id, http=None: calls.append(("click", station_id)))
    return calls


def test_titles_and_abc_names():
    assert radio.split_title("Queen - Under Pressure") == ("Queen", "Under Pressure")
    assert radio.split_title("Just a jingle") == (None, "Just a jingle")
    assert radio.abc_key("ABC triple j (NSW)") == "triplej"
    assert radio.abc_key("triple j Unearthed") == "unearthed"
    assert radio.abc_key("ABC Double J (WA)") == "doublej"
    assert radio.abc_key("Nova 96.9") is None


def test_song_names_are_taken_out_of_the_stream(monkeypatch):
    data = icy([b"A" * 8, b"B" * 8, b"C" * 8], ["Queen - Under Pressure", "", "Daft Punk - One More Time"])
    resp = Resp(data, {"icy-metaint": "8", "content-type": "audio/mpeg"})
    monkeypatch.setattr(radio, "_open", lambda url, headers=None: resp)
    st = radio.Station(id="11111111-aaaa", name="Test FM", url="https://radio.example/test.mp3")
    ctype, body = radio.open_stream(st)
    assert ctype == "audio/mpeg"
    assert b"".join(body) == b"A" * 8 + b"B" * 8 + b"C" * 8     # the audio alone
    now = radio.on_air(st)
    assert (now.artist, now.title) == ("Daft Punk", "One More Time")
    assert resp.closed
    assert radio._streams.acquire(blocking=False)               # its place is free again
    radio._streams.release()


def test_stations_never_come_from_this_pc_or_the_home_network():
    with pytest.raises(radio.RadioError):
        radio._open("http://192.168.1.10:8000/stream")
    with pytest.raises(radio.RadioError):
        radio._open("http://127.0.0.1:4747/api/library")


def test_radio_for_a_parent(monkeypatch, directory):
    data = icy([b"X" * 8, b"Y" * 8], ["Queen - Under Pressure", "Queen - Under Pressure"])
    monkeypatch.setattr(radio, "_open", lambda url, headers=None: Resp(data, {"icy-metaint": "8",
                                                                               "content-type": "audio/aacp"}))
    with make_client() as c:
        h = login(c)
        home = c.get("/api/radio/home", headers=h).json()
        assert home["country"] == "AU" and not home["kid"]
        names = [s["name"] for s in home["near_you"]]
        assert names == ["Test FM", "ABC triple j (NSW)"]                     # the broken one is left out
        tj = home["near_you"][1]
        assert tj["favicon"] is None                                            # http logos aren't shown
        assert c.get("/api/radio/search", headers=h).status_code == 400
        found = c.get("/api/radio/search?q=test", headers=h).json()["stations"]
        assert [s["id"] for s in found] == ["11111111-aaaa"]

        fav = c.put("/api/radio/stations/11111111-aaaa/favourite", headers=h, json={"favourite": True}).json()
        assert fav["favourite"]
        r = c.get(found[0]["stream_url"], headers=h)
        assert r.status_code == 200 and r.content == b"X" * 8 + b"Y" * 8
        assert r.headers["content-type"].startswith("audio/aac")
        assert ("click", "11111111-aaaa") in directory
        home = c.get("/api/radio/home", headers=h).json()
        assert [s["name"] for s in home["favourites"]] == ["Test FM"]
        assert [s["name"] for s in home["recent"]] == ["Test FM"]
        now = c.get("/api/radio/stations/11111111-aaaa/now", headers=h).json()
        assert now["artist"] == "Queen" and now["title"] == "Under Pressure"

        # save the song on air: found on YouTube Music, downloaded like any song
        from dielify import discovery
        from dielify.yt_adapter import YTItem
        monkeypatch.setattr(discovery, "find_song", lambda call, profile, artist, title:
                            YTItem("song", "s1", "Under Pressure", ["Queen"], "Hot Space"))
        saved = c.post("/api/radio/stations/11111111-aaaa/save", headers=h).json()
        assert saved["queued"] and saved["song"]["id"] == "s1"
        jobs = c.get("/api/downloads", headers=h).json()["downloads"]
        assert jobs and jobs[0]["request_type"] == "radio"
        wait_done(c, h, jobs[0]["id"])
        again = c.post("/api/radio/stations/11111111-aaaa/save", headers=h).json()
        assert not again["queued"] and "already in your library" in again["message"]

        # Subsonic apps get the favourites with the stations' own addresses
        sub = c.get("/rest/getInternetRadioStations.view", params={"u": "josh", "p": "sesame", "f": "json",
                                                                   "v": "1.16.1", "c": "t"}).json()
        st = sub["subsonic-response"]["internetRadioStations"]["internetRadioStation"]
        assert [(x["name"], x["streamUrl"]) for x in st] == [("Test FM", "https://radio.example/test.mp3")]

        # the directory is down: favourites and recent still show
        monkeypatch.setattr(radio, "_get", lambda *a, **k: (_ for _ in ()).throw(radio.RadioError("down")))
        radio._lists.clear()
        home = c.get("/api/radio/home", headers=h).json()
        assert home["near_you"] == [] and [s["name"] for s in home["favourites"]] == ["Test FM"]


def test_kids_hear_only_the_stations_a_parent_picked(monkeypatch):
    monkeypatch.setattr(radio, "_open", lambda url, headers=None: Resp(b"Z" * 32, {"content-type": "audio/mpeg"}))
    settings.set_value("active_profile", "josh")
    with make_client() as c:
        desk = {"Authorization": f"Bearer {auth.enable_desktop_token()}"}
        r = c.post("/api/desktop/people", headers=desk, json={"name": "emma"})
        kid = login(c, "emma", r.json()["password"], device="emma's phone")
        home = c.get("/api/radio/home", headers=kid).json()
        assert home["kid"] and home["near_you"] == [] and home["popular"] == []
        assert c.get("/api/radio/stations/11111111-aaaa/stream", headers=kid).status_code == 403
        assert c.get("/api/radio/search?q=test", headers=kid).json()["stations"] == []

        ctl = c.get("/api/desktop/people/emma/controls", headers=desk).json()
        ctl["radio_stations"] = ["11111111-aaaa"]
        assert c.put("/api/desktop/people/emma/controls", headers=desk, json=ctl).status_code == 200
        home = c.get("/api/radio/home", headers=kid).json()
        assert [s["name"] for s in home["near_you"]] == ["Test FM"]
        assert [s["name"] for s in c.get("/api/radio/search?q=test", headers=kid).json()["stations"]] == ["Test FM"]
        assert c.get("/api/radio/stations/11111111-aaaa/stream", headers=kid).status_code == 200
        assert c.get("/api/radio/stations/22222222-bbbb/stream", headers=kid).status_code == 403

        ctl.update(quiet_hours=True, quiet_from="00:00", quiet_to="23:59")
        c.put("/api/desktop/people/emma/controls", headers=desk, json=ctl)
        assert c.get("/api/radio/stations/11111111-aaaa/stream", headers=kid).status_code == 403


def test_a_station_moved_between_devices_stays_a_station():
    from dielify.remote import clean_song
    assert clean_song({"radio": "11111111-aaaa", "title": "Test FM", "track_id": 4, "duration_s": 99}) == \
        {"radio": "11111111-aaaa", "title": "Test FM"}
