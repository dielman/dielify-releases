"""The network server: Subsonic API now, our own /api endpoints from Phase 3.

Security: it listens only on loopback, home-network (private) and Tailscale
addresses, never on all interfaces. Request logs never include query strings,
because Subsonic clients put login tokens there.
"""

from __future__ import annotations

import ipaddress
import logging
import socket
import threading
import time
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from . import __version__
from . import settings as settings_mod
from .downloads import DownloadQueue
from .settings import Settings, check_bind_address, is_allowed_bind, reach_allows

log = logging.getLogger("dielify.server")

SHUTDOWN_GRACE_S = 3
UI_DIR = Path(__file__).with_name("ui")
# The desktop window holds the PC-only key, so its page may only run Dielify's own script and only talk to
# Dielify. Pictures may come from any https address (1.1: podcast feeds keep their cover art anywhere); a
# picture can't run code or read the page.
UI_CSP = ("default-src 'self'; script-src 'self'; connect-src 'self'; media-src 'self'; "
          "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; "
          "img-src 'self' data: https:")


def create_app(queue: DownloadQueue | None = None) -> FastAPI:
    from .custom_api import router as custom_router
    from .custom_api import youtube
    from .desktop_api import router as desktop_router
    from .pair_api import router as pair_router
    from .playlist_api import router as playlist_router
    from .podcast_api import router as podcast_router
    from .remote import router as remote_router
    from .discovery import Discovery
    from .kids import Checker
    from .leveller import Leveller
    from .mixes import MixMaker
    from .playlists import Playlists
    from .releases import ReleaseWatcher
    from .subsonic_api import router as subsonic_router
    from . import subsonic_books
    subsonic_books.install()  # audiobooks as their own library in Subsonic apps (1.2 step 3)

    queue = queue or DownloadQueue()
    playlists = Playlists(youtube.call, queue)
    mix_maker = MixMaker(youtube.call)
    outside = Discovery(youtube.call)
    leveller = Leveller()
    kids_check = Checker(youtube.background)
    # new releases from people's artists: read at quiet moments (people's requests go first)
    releases = ReleaseWatcher(lambda p: (lambda fn, *a: youtube.background(p, fn, *a)), queue)
    # cover colours (fast, on this PC) and artist photos (one YouTube search each, at quiet moments)
    from .artwork import Worker as ArtworkWorker
    artwork_worker = ArtworkWorker(youtube.background)
    # songs saved without their album while YouTube sent empty answers (details.py)
    from .details import Worker as DetailsWorker
    details_worker = DetailsWorker(youtube.background)
    # the PC installs app updates on TVs that can't install them themselves (tvupdate.py)
    from .remote import tv_playing
    from .tvupdate import Worker as TvUpdater
    tv_updater = TvUpdater(tv_playing)
    # songs below Premium quality get a full-quality copy while the account is Premium (upgrades.py)
    from .upgrades import Worker as Upgrader
    upgrader = Upgrader(queue)
    # podcasts: new episodes of followed shows download by themselves (podcasts.py, step 3)
    from .podcasts import Worker as PodcastWorker
    podcast_worker = PodcastWorker(youtube.background, queue)
    try:  # podcasts live outside the music folder (moves 1.0.1 / 1.0.2's episodes out of it)
        from .podcasts import ensure_folder
        ensure_folder()
    except Exception:  # noqa: BLE001 - never stops Dielify starting; tried again next start
        logging.getLogger(__name__).exception("Couldn't set up the podcasts folder")
    try:  # 1.0.7: no household subfolders in the music / podcasts / audiobooks folders (folders.py)
        from .folders import flatten_all
        flatten_all()
    except Exception:  # noqa: BLE001 - carries on next start; nothing is overwritten
        logging.getLogger(__name__).exception("Couldn't move files out of the household subfolders")
    from . import podcasts as podcasts_mod
    podcasts_mod.QUEUE, podcasts_mod.WORKER = queue, podcast_worker
    # audiobooks (1.2): their own folder, scanned at start and every 6 h, new books matched (books.py, bookmatch.py)
    from .bookmatch import Matcher as BookMatcher
    from .books import Worker as BookWorker
    book_worker = BookWorker(BookMatcher())
    from .watch import for_server as folder_watcher  # songs / books put in their folders show up by themselves
    watcher = folder_watcher(book_worker)
    try:
        from .books import ensure_folder as ensure_books_folder
        ensure_books_folder()
    except Exception:  # noqa: BLE001 - never stops Dielify starting
        logging.getLogger(__name__).exception("Couldn't set up the audiobooks folder")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # More threads for the plain (non-async) endpoints than anyio's 40, so slow YouTube
        # lookups can't take every one of them.
        import anyio.to_thread
        anyio.to_thread.current_default_thread_limiter().total_tokens = 100
        queue.start()
        # keeps yt-dlp & co. working by itself, and restarts the download queue if it ever stops
        from .deps import manager as deps_manager
        deps_manager.queue = queue
        deps_manager.start()
        playlists.start()
        mix_maker.start()
        leveller.start()
        kids_check.start()
        releases.start()
        artwork_worker.start()
        details_worker.start()
        tv_updater.start()
        upgrader.start()
        podcast_worker.start()
        book_worker.start()
        watcher.start()
        # outside discovery (radio charts, ListenBrainz) is off: Josh didn't want single-song
        # shelves on Discover (8 Nov). The code and /api/discover/outside stay for now.
        yield
        watcher.stop()
        book_worker.stop()
        podcast_worker.stop()
        upgrader.stop()
        tv_updater.stop()
        artwork_worker.stop()
        details_worker.stop()
        releases.stop()
        kids_check.stop()
        leveller.stop()
        mix_maker.stop()
        playlists.stop()
        deps_manager.stop()
        queue.stop()

    # /api/openapi.json is the Android app's contract (also saved in docs/openapi.json).
    app = FastAPI(title="Dielify", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
    app.state.queue = queue
    app.state.podcasts = podcast_worker
    app.state.books = book_worker
    app.state.playlists = playlists
    app.state.mixes = mix_maker
    app.state.leveller = leveller
    app.state.kids_check = kids_check
    app.state.discovery = outside
    app.state.releases = releases
    app.include_router(subsonic_router)
    app.include_router(custom_router)
    app.include_router(playlist_router)
    app.include_router(podcast_router)
    from .book_api import router as book_router
    app.include_router(book_router)
    from .videos_api import router as videos_router
    app.include_router(videos_router)
    from .radio_api import router as radio_router
    app.include_router(radio_router)
    from .home_api import router as home_router
    app.include_router(home_router)
    app.include_router(remote_router)
    app.include_router(desktop_router)
    app.include_router(pair_router)
    # The desktop app's screens. They hold no data; everything comes from /api with a key.
    app.mount("/ui", StaticFiles(directory=UI_DIR, html=True), name="ui")

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        """Say what went wrong instead of a bare 500. The full details are only shown to
        the desktop window on this PC; phones get a short message."""
        from fastapi.responses import JSONResponse

        from .auth import is_desktop_token
        from .paths import app_data_dir
        bearer = request.headers.get("authorization", "")[7:] or request.query_params.get("token")
        if is_desktop_token(bearer, request.client.host if request.client else None):
            detail = (f"Dielify hit an error: {type(exc).__name__}: {exc}  "
                      f"(details in {app_data_dir() / 'logs' / 'server.log'})")
        else:
            detail = "Dielify hit an unexpected error on the PC."
        return JSONResponse({"detail": detail}, status_code=500)

    @app.get("/api/health", tags=["status"])
    async def health() -> dict:  # async: answers even when every worker thread is busy
        return {"status": "ok", "version": __version__}

    app.add_middleware(ReachGuard)

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        start = time.perf_counter()
        client = request.client.host if request.client else "?"
        try:
            response = await call_next(request)
        except Exception:
            log.exception("%s %s %s failed", client, request.method, request.url.path)
            raise
        # path only: the query string can hold passwords and tokens
        log.info("%s %s %s %d %.0fms", client, request.method, request.url.path,
                 response.status_code, (time.perf_counter() - start) * 1000)
        if request.url.path.startswith("/ui"):
            response.headers["Content-Security-Policy"] = UI_CSP
            # the window must never mix an old cached page with new code after an update:
            # always ask (a 304 when nothing changed, so it costs nothing)
            response.headers["Cache-Control"] = "no-cache"
        return response

    return app


class ReachGuard:
    """"Who can connect" (1.0.14): turns away devices on a network the setting leaves out, at once (the PC stops
    listening there at the next start). Plain ASGI, so it covers remote control's WebSocket as well as requests."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            client = (scope.get("client") or ("", 0))[0]
            reach = settings_mod.load().reach
            # /api/health still answers (it holds nothing): a phone then finds the PC and gets the reason below, instead
            # of "Can't reach your PC. Check that Dielify is running" (1.0.15)
            if (reach != "both" and client and not reach_allows(client, reach)
                    and scope.get("path") != "/api/health"):
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                    return
                body = (b'{"detail":"This PC only lets in devices on ' +
                        (b'its home network' if reach == "home" else b'Tailscale') +
                        b'. To change that, on the PC: Settings > People & phones > Who can connect."}')
                await send({"type": "http.response.start", "status": 403,
                            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


def lan_addresses() -> list[str]:
    """This PC's IPv4 addresses on home networks and Tailscale."""
    found = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except socket.gaierror:
        pass
    allowed = [ip for ip in found
               if is_allowed_bind(ipaddress.ip_address(ip)) and not ipaddress.ip_address(ip).is_loopback]
    return sorted(allowed, key=ipaddress.ip_address)


def bind_addresses(s: Settings) -> list[str]:
    if s.server_bind == "auto":   # only the networks "Who can connect" allows (1.0.14)
        return ["127.0.0.1", *[a for a in lan_addresses() if reach_allows(a, s.reach)]]
    addrs = [a.strip() for a in s.server_bind.split(",") if a.strip()]
    for a in addrs:
        check_bind_address(a)  # never 0.0.0.0, never public
    return addrs


def _listen(addr: str, port: int) -> socket.socket:
    family = socket.AF_INET6 if ":" in addr else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: no port hijacking by other apps
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    sock.bind((addr, port))
    sock.listen(128)
    sock.setblocking(False)
    return sock


def _not_a_dropped_connection(record: logging.LogRecord) -> bool:
    """Windows' asyncio logs a full error with traceback each time a phone or TV drops a
    connection (ConnectionResetError in _call_connection_lost). Nothing is wrong, and 63 of
    them hid the real errors in Josh's log (10 Nov), so they're left out."""
    exc = record.exc_info[1] if record.exc_info else None
    return not (isinstance(exc, ConnectionResetError) and "_call_connection_lost" in record.getMessage())


def setup_file_logging() -> Path:
    """Server requests -> %LOCALAPPDATA%\\Dielify\\logs\\server.log (no secrets)."""
    from .paths import app_data_dir
    logs = app_data_dir() / "logs"
    logs.mkdir(exist_ok=True)
    # 5 MB x 7: about two weeks (2 MB x 3 held only 4 days, so the cause of a stop on 22 Nov was gone)
    fh = RotatingFileHandler(logs / "server.log", maxBytes=5_000_000, backupCount=6, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(fh)
    logging.getLogger("asyncio").addFilter(_not_a_dropped_connection)
    if root.level > logging.WARNING or root.level == logging.NOTSET:
        root.setLevel(logging.WARNING)
    for name in ("dielify.server", "dielify.subsonic_api", "dielify.downloads", "dielify.remote", "dielify.details",
                 "dielify.deps"):
        logging.getLogger(name).setLevel(logging.INFO)
    # a crash in any background thread is written down (it used to vanish: the download queue
    # stopped on 22 Nov 2026 and nothing said why)
    import threading

    def thread_crashed(args) -> None:
        logging.getLogger("dielify.threads").error(
            "Thread %s stopped with an error", args.thread.name if args.thread else "?",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
    threading.excepthook = thread_crashed
    return logs / "server.log"


def _sockets(s: Settings, addrs: list[str]) -> list[socket.socket]:
    sockets = []
    for a in addrs:
        try:
            sockets.append(_listen(a, s.server_port))
        except OSError as e:
            log.warning("Can't listen on %s:%d (%s)", a, s.server_port, e)
    if not sockets:
        raise OSError(f"Could not listen on any address (port {s.server_port} in use?)")
    return sockets


def _config(queue: DownloadQueue | None = None) -> uvicorn.Config:
    # A paused phone holds its stream open without reading, so a graceful shutdown
    # would wait for it forever: give open connections a few seconds, then close them.
    logging.getLogger("uvicorn.error").addFilter(_ExpectedShutdownNoise())
    # log_config=None: uvicorn's own logging setup checks the console for colour
    # support and crashes when there is no console (the installed app). Its messages
    # then go to our log file through the root logger instead.
    logging.getLogger("uvicorn").setLevel(logging.WARNING)
    return uvicorn.Config(create_app(queue), access_log=False, log_config=None, use_colors=False,
                          server_header=False, timeout_graceful_shutdown=SHUTDOWN_GRACE_S)


ADDRESS_CHECK_S = 30


# Every address the server listens on right now (filled by AddressWatcher). Phones learn
# them from /api/me, so a phone that signed in at home also knows the Tailscale address.
LISTENING: set[str] = set()


def phone_addresses(port: int) -> list[str]:
    """"ip:port" for each non-loopback address this PC listens on, home network first."""
    ips = [a for a in LISTENING if not a.startswith("127.") and a != "::1"]
    return [f"{a}:{port}" for a in sorted(ips, key=lambda a: (a.startswith("100."), a))]


class AddressWatcher:
    """Also listen on addresses that appear after start-up. Tailscale often connects
    after Dielify has started with Windows; without this, phones away from home could
    never reach the PC until Dielify was restarted. Only with server_bind = "auto",
    and only ever on loopback, home-network or Tailscale addresses."""

    def __init__(self, s: Settings, app, bound: list[str]):
        self.s, self.app, self.bound = s, app, set(bound)
        LISTENING.update(self.bound)
        self.extra: list[uvicorn.Server] = []
        self._stop = threading.Event()
        from .announce import Announcer
        self.announcer = Announcer(s.server_port)  # so the TV app finds this PC (0.9.10)

    def start(self) -> None:
        threading.Thread(target=self.announcer.update, args=(sorted(self.bound),), daemon=True,
                         name="dielify-announce").start()
        if self.s.server_bind == "auto":
            threading.Thread(target=self._loop, name="dielify-addresses", daemon=True).start()

    def check(self) -> list[str]:
        added = []
        from dataclasses import replace
        # "Who can connect" may have changed since start: a network it now allows is listened on within 30 s
        for addr in bind_addresses(replace(self.s, reach=settings_mod.load().reach)):  # never 0.0.0.0, never public
            if addr in self.bound:
                continue
            try:
                sock = _listen(addr, self.s.server_port)
            except OSError as e:
                log.warning("Can't listen on new address %s:%d (%s)", addr, self.s.server_port, e)
                continue
            # Same app, its own small server; lifespan off so the download queue isn't
            # started a second time.
            srv = uvicorn.Server(uvicorn.Config(
                self.app, lifespan="off", access_log=False, log_config=None, use_colors=False,
                server_header=False, timeout_graceful_shutdown=SHUTDOWN_GRACE_S))
            threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True,
                             name=f"dielify-server-{addr}").start()
            self.extra.append(srv)
            self.bound.add(addr)
            LISTENING.add(addr)
            added.append(addr)
            log.info("Now also listening on %s:%d", addr, self.s.server_port)
        return added

    def _loop(self) -> None:
        while not self._stop.wait(ADDRESS_CHECK_S):
            try:
                if self.check():
                    self.announcer.update(sorted(self.bound))
            except Exception:
                log.exception("Address check failed")

    def stop(self) -> None:
        self._stop.set()
        self.announcer.close()
        for srv in self.extra:
            srv.should_exit = True


def run(s: Settings, addrs: list[str]) -> None:
    """`dielify serve`: run in the foreground until Ctrl+C."""
    sockets = _sockets(s, addrs)
    config = _config()
    watcher = AddressWatcher(s, config.app, [sk.getsockname()[0] for sk in sockets])
    watcher.start()
    try:
        _Server(config).run(sockets=sockets)
    finally:
        watcher.stop()


def start_background(s: Settings, addrs: list[str]) -> uvicorn.Server:
    """The desktop app: run the server on a background thread. Stop it with
    `server.should_exit = True`. Raises OSError if the port is taken."""
    if "127.0.0.1" not in addrs:
        addrs = ["127.0.0.1", *addrs]  # the desktop window talks to localhost
    sockets = _sockets(s, addrs)
    if not any(sk.getsockname()[0] == "127.0.0.1" for sk in sockets):
        for sk in sockets:
            sk.close()
        raise OSError(f"Port {s.server_port} is already in use on this PC")
    srv = uvicorn.Server(_config())
    thread = threading.Thread(target=srv.run, kwargs={"sockets": sockets}, name="dielify-server", daemon=True)
    thread.start()
    for _ in range(100):  # wait until it's accepting connections
        if srv.started:
            break
        time.sleep(0.05)
    srv.watcher = AddressWatcher(s, srv.config.app, [sk.getsockname()[0] for sk in sockets])
    srv.watcher.start()
    return srv


class _Server(uvicorn.Server):
    def handle_exit(self, sig, frame) -> None:
        if not self.should_exit:
            print(f"Stopping… (open phone connections are closed within {SHUTDOWN_GRACE_S} s; "
                  "press Ctrl+C again to stop at once)", flush=True)
        super().handle_exit(sig, frame)


class _ExpectedShutdownNoise(logging.Filter):
    """Cutting off a paused phone's stream on shutdown is normal, not an error."""
    def filter(self, record: logging.LogRecord) -> bool:
        return "timeout graceful shutdown exceeded" not in record.getMessage()
