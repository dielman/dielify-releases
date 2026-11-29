"""Dielify — self-hosted YouTube Music player."""

__version__ = "0.9.17"  # the one version number: app, installer and updater all read it
APP_NAME = "Dielify"

# Newer yt-dlp / ytmusicapi / Deno that Dielify downloaded itself (deps.py) are used instead of
# the built-in ones: set up before anything imports them.
from . import depsboot as _depsboot  # noqa: E402

_depsboot.activate()
