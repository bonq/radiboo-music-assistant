"""Tests of turning radi.boo API answers into media items."""

from types import SimpleNamespace
from typing import Any

from music_assistant_models.enums import AlbumType

from radiboo.api import pkce_pair, server_urls
from radiboo.parsers import parse_album, parse_station, parse_track

API = "https://api.radi.boo"
PROVIDER: Any = SimpleNamespace(api_url=API, instance_id="radiboo--test", domain="radiboo")

SONG: dict[str, Any] = {
    "id": "7d3c2c1e-0000-4000-8000-000000000001",
    "title": "Night Drive",
    "durationMs": 201500,
    "explicit": False,
    "trackNo": 2,
    "artist": {"name": "Neon Wolves", "slug": "neon-wolves"},
    "release": {
        "id": "7d3c2c1e-0000-4000-8000-0000000000aa",
        "title": "Late",
        "path": "/artist/neon-wolves/late-k3x9a2bq",
    },
    "path": "/artist/neon-wolves/late/night-drive-k3x9a2bq",
    "cover": "https://media.radi.boo/images/signed",
}


def test_track_uses_stable_art_and_ids() -> None:
    """A song becomes a track with the release as album and art that does not expire."""
    track = parse_track(PROVIDER, SONG, position=3)
    assert track.item_id == SONG["id"]
    assert track.duration == 202
    assert track.position == 3
    assert [artist.item_id for artist in track.artists] == ["neon-wolves"]
    assert track.album is not None
    assert track.album.item_id == SONG["release"]["id"]
    assert track.metadata.images
    assert track.metadata.images[0].path == f"{API}/art/release/{SONG['release']['id']}.jpg"


def test_album_kind_and_year() -> None:
    """A release keeps its kind and year."""
    album = parse_album(
        PROVIDER,
        {
            "id": "r1",
            "title": "Late",
            "kind": "ep",
            "releaseDate": "2026-11-02",
            "artist": {"name": "Neon Wolves", "slug": "neon-wolves"},
        },
    )
    assert album.album_type == AlbumType.EP
    assert album.year == 2026


def test_station_is_dynamic() -> None:
    """A station is an endless playlist."""
    station = parse_station(PROVIDER, "style:synthwave", "Synthwave", "/art/style/synthwave.png")
    assert station.is_dynamic
    assert not station.is_editable


def test_servers_and_pkce() -> None:
    """Unknown servers fall back to radi.boo; the challenge has the length radi.boo expects."""
    assert server_urls("staging.radi.boo") == (
        "https://staging.radi.boo",
        "https://staging-api.radi.boo",
    )
    assert server_urls("evil.example") == ("https://radi.boo", "https://api.radi.boo")
    _, challenge = pkce_pair()
    assert len(challenge) == 43
