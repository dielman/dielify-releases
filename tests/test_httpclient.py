"""YouTube Music calls survive a connection YouTube dropped (Josh's log, 4-6 Dec: ~50 x 10054)."""

import socket
import struct
import threading

from dielify.httpclient import youtube_session


def _server(resets: int):
    """Answers POSTs with 200, after slamming the first `resets` connections shut (RST, no answer)."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    seen = {"n": 0}

    def run():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            data = b""
            while b"\r\n\r\n" not in data:  # the whole request: closing with unread bytes = a reset on Windows
                data += c.recv(65536)
            head, body = data.split(b"\r\n\r\n", 1)
            length = int(next((ln.split(b":")[1] for ln in head.split(b"\r\n")
                               if ln.lower().startswith(b"content-length")), b"0"))
            while len(body) < length:
                body += c.recv(65536)
            seen["n"] += 1
            if seen["n"] <= resets:
                c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                c.close()  # = ConnectionResetError on the client
            else:
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
                c.close()
    threading.Thread(target=run, daemon=True).start()
    return srv, seen


def test_a_dropped_connection_is_tried_again_even_for_posts():
    srv, seen = _server(resets=1)
    try:
        r = youtube_session(timeout=5).post(f"http://127.0.0.1:{srv.getsockname()[1]}/youtubei/v1/next", json={})
        assert r.status_code == 200 and seen["n"] == 2
    finally:
        srv.close()


def test_ytmusicapi_uses_it():
    from dielify.yt_adapter import YTMusicAdapter
    a = YTMusicAdapter(request_delay_s=0)
    adapter = a._yt._session.get_adapter("https://music.youtube.com/")
    assert adapter.max_retries.read == 1 and adapter.max_retries.allowed_methods is None
