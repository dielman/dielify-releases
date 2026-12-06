"""One way to make long-lived HTTP sessions that survive dropped idle connections.

Sessions keep connections open between requests. Servers (GitHub, YouTube) close idle
ones at their end, and the next request on such a connection fails with "Connection
aborted / ConnectionResetError 10054". Retrying GETs on a fresh connection fixes that.
"""

from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def youtube_session(timeout: float = 30) -> requests.Session:
    """The session ytmusicapi talks to YouTube Music with. Its own had no retries, and YouTube
    Music's calls are POSTs (which retrying_session leaves alone), so every call that landed on a
    connection YouTube had dropped failed: Josh's log, 4-6 Dec, ~50 x "Connection aborted /
    10054" (TV: "Loading the mix failed"; the queue's sign-in check paused downloads 5 min each).
    Connection errors are retried on a fresh connection, any method: YouTube Music's calls are
    lookups, and a dropped idle connection means the request never reached YouTube."""
    from functools import partial
    s = requests.Session()
    retry = Retry(total=2, connect=2, read=1, status=0, other=0, backoff_factor=0.3,
                  allowed_methods=None, raise_on_status=False)
    adapter = HTTPAdapter(max_retries=retry)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    s.request = partial(s.request, timeout=timeout)  # type: ignore[method-assign]  (as ytmusicapi does)
    return s


def retrying_session() -> requests.Session:
    s = requests.Session()
    retry = Retry(total=3, connect=3, read=3, backoff_factor=0.5, allowed_methods=frozenset({"GET"}),
                  status_forcelist=(502, 503, 504), raise_on_status=False)
    adapter = HTTPAdapter(max_retries=retry)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    return s
