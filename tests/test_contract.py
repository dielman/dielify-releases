"""docs/openapi.json is the contract the phone/TV app is tested against (android/app/src/test/.../ContractTest.kt).
It was 8 releases stale when the phone tests were added (29 Nov 2026); this keeps it current."""

import json
from pathlib import Path

from dielify.server import create_app

SPEC = Path(__file__).resolve().parents[1] / "docs" / "openapi.json"


def test_the_api_description_the_phone_is_tested_against_is_current():
    now = create_app().openapi()
    saved = json.loads(SPEC.read_text(encoding="utf-8"))
    now["info"].pop("version", None)
    saved["info"].pop("version", None)
    assert now == saved, ("docs/openapi.json is out of date. Run: .venv\\Scripts\\dielify server openapi "
                          "--out docs/openapi.json (then the phone's ContractTest checks the change)")


def test_shared_rules_fixture_matches_the_pc():
    """tests/fixtures/shared_rules.json: the phone's LogicTest checks its rating keys against the same table."""
    from dielify.ratings import artist_key, split_artists
    fx = json.loads((Path(__file__).parent / "fixtures" / "shared_rules.json").read_text(encoding="utf-8"))
    assert all(artist_key(n) == k for n, k in fx["artist_key"].items())
    assert all(split_artists(t) == p for t, p in fx["split_artists"].items())
    from dielify.books import series_key
    assert all(series_key(n) == k for n, k in fx["series_key"].items())


def test_no_two_api_types_share_a_name():
    """Two modules with a model of the same name (book_api.Shelf vs custom_api.Shelf, 30 Nov) make FastAPI rename
    both to dielify__module__Name, and the phone's ContractTest then can't find them. AddSongs is old and the phone
    doesn't use it."""
    names = create_app().openapi()["components"]["schemas"]
    clashes = {n.rsplit("__", 1)[1] for n in names if n.startswith("dielify__")}
    assert clashes <= {"AddSongs"}, f"give these models their own names: {sorted(clashes - {'AddSongs'})}"
