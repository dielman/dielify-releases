

def test_the_address_really_connected_to_is_checked(monkeypatch):
    """Review 1 Dec 2026: DNS rebinding (the name passes the check, then the request's own lookup lands at home)."""
    import types

    import pytest as _p

    from dielify import rss

    def resp(peer):
        sock = types.SimpleNamespace(getpeername=lambda: (peer, 80))
        r = types.SimpleNamespace(raw=types.SimpleNamespace(connection=types.SimpleNamespace(sock=sock)),
                                  status_code=200, headers={}, close=lambda: None)
        return r
    monkeypatch.setattr(rss, "check_address", lambda u: u)
    for peer in ("127.0.0.1", "192.168.1.249", "100.73.103.100"):
        http = types.SimpleNamespace(get=lambda *a, peer=peer, **k: resp(peer))
        with _p.raises(rss.FeedError):
            rss.open_url("https://feeds.example.com/x.xml", http=http)
    http = types.SimpleNamespace(get=lambda *a, **k: resp("93.184.216.34"))
    assert rss.open_url("https://feeds.example.com/x.xml", http=http).status_code == 200
