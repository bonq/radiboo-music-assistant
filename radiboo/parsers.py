"""Turn radi.boo API answers into Music Assistant media items."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from music_assistant_models.enums import AlbumType, ContentType, ImageType, MediaType
from music_assistant_models.media_items import (
    Album,
    Artist,
    AudioFormat,
    BrowseFolder,
    MediaItemImage,
    MediaItemMetadata,
    Playlist,
    ProviderMapping,
    Track,
    UniqueList,
)

if TYPE_CHECKING:
    from . import RadibooProvider

# radi.boo streams HE-AAC in an .m4a container
STREAM_FORMAT = AudioFormat(content_type=ContentType.MP4A, codec_type=ContentType.AAC)
ALBUM_TYPES = {"single": AlbumType.SINGLE, "ep": AlbumType.EP, "album": AlbumType.ALBUM}

# station ids: a Style Station, a Mood Channel or the listener's own mix
STATION_STYLE = "style:"
STATION_CHANNEL = "channel:"
STATION_MIX = "mix"


def image(provider: RadibooProvider, url: str | None) -> UniqueList[MediaItemImage] | None:
    """
    Return the images of an item that has the given image URL.

    :param provider: The provider the item belongs to.
    :param url: The image URL, or None when the item has none.
    """
    if not url:
        return None
    return UniqueList(
        [
            MediaItemImage(
                type=ImageType.THUMB,
                path=url,
                provider=provider.instance_id,
                remotely_accessible=True,
            )
        ]
    )


def parse_artist(provider: RadibooProvider, data: dict[str, Any]) -> Artist:
    """
    Return the artist in an API answer.

    :param provider: The provider the artist belongs to.
    :param data: The artist as the API gives it, with at least a slug and a name.
    """
    slug = str(data["slug"])
    return Artist(
        item_id=slug,
        provider=provider.instance_id,
        name=str(data.get("name") or slug),
        provider_mappings={_mapping(provider, slug)},
        metadata=MediaItemMetadata(
            description=data.get("bio") or None,
            images=image(provider, f"{provider.api_url}/art/artist/{slug}.jpg"),
        ),
    )


def parse_album(provider: RadibooProvider, data: dict[str, Any]) -> Album:
    """
    Return the release in an API answer as an album.

    :param provider: The provider the album belongs to.
    :param data: The release as the API gives it.
    """
    release_id = str(data["id"])
    album = Album(
        item_id=release_id,
        provider=provider.instance_id,
        name=str(data.get("title") or ""),
        album_type=ALBUM_TYPES.get(str(data.get("kind")), AlbumType.UNKNOWN),
        provider_mappings={_mapping(provider, release_id, STREAM_FORMAT)},
        metadata=MediaItemMetadata(
            images=image(provider, f"{provider.api_url}/art/release/{release_id}.jpg"),
        ),
    )
    if artist := data.get("artist") or _artist_of(data):
        album.artists = UniqueList([parse_artist(provider, artist)])
    if (date := data.get("releaseDate")) and str(date)[:4].isdigit():
        album.year = int(str(date)[:4])
    return album


def parse_track(provider: RadibooProvider, data: dict[str, Any], position: int = 0) -> Track:
    """
    Return the song in an API answer as a track.

    :param provider: The provider the track belongs to.
    :param data: The song as the API gives it.
    :param position: The position of the track in a list, 0 when it is in none.
    """
    song_id = str(data["id"])
    release = data.get("release")
    track = Track(
        item_id=song_id,
        provider=provider.instance_id,
        name=str(data.get("title") or ""),
        duration=round((data.get("durationMs") or 0) / 1000),
        track_number=data.get("trackNo") or 0,
        disc_number=1,
        position=position,
        provider_mappings={_mapping(provider, song_id, STREAM_FORMAT)},
        metadata=MediaItemMetadata(
            explicit=bool(data.get("explicit")),
            lyrics=data.get("lyrics") or None,
            genres={style["name"] for style in data.get("styles") or [] if style.get("name")}
            or None,
            images=image(provider, f"{provider.api_url}/art/release/{release['id']}.jpg")
            if release
            else None,
        ),
    )
    if artist := data.get("artist"):
        track.artists = UniqueList([parse_artist(provider, artist)])
    if release:
        track.album = parse_album(
            provider, {"id": release["id"], "title": release.get("title"), "artist": artist}
        )
    return track


def parse_playlist(provider: RadibooProvider, data: dict[str, Any]) -> Playlist:
    """
    Return the listener's playlist in an API answer.

    :param provider: The provider the playlist belongs to.
    :param data: The playlist as the API gives it.
    """
    playlist_id = str(data["id"])
    covers = data.get("covers") or []
    return Playlist(
        item_id=playlist_id,
        provider=provider.instance_id,
        name=str(data.get("title") or ""),
        owner=str((data.get("owner") or {}).get("name") or ""),
        provider_mappings={_mapping(provider, playlist_id)},
        metadata=MediaItemMetadata(
            description=data.get("description") or None,
            images=image(provider, covers[0] if covers and isinstance(covers[0], str) else None),
        ),
    )


def parse_station(provider: RadibooProvider, station_id: str, name: str, art: str) -> Playlist:
    """
    Return a station as a dynamic playlist, which hands out a fresh run of songs each time.

    :param provider: The provider the station belongs to.
    :param station_id: The station id, such as style:synthwave or channel:night-drive.
    :param name: The name of the station.
    :param art: The path of its tile art on the API, such as /art/style/synthwave.png.
    """
    return Playlist(
        item_id=station_id,
        provider=provider.instance_id,
        name=name,
        owner="radi.boo",
        is_dynamic=True,
        provider_mappings={_mapping(provider, station_id)},
        metadata=MediaItemMetadata(images=image(provider, f"{provider.api_url}{art}")),
    )


def folder(provider: RadibooProvider, path: str, name: str) -> BrowseFolder:
    """
    Return a browse folder of this provider.

    :param provider: The provider the folder belongs to.
    :param path: The path inside the provider, such as stations/electronic.
    :param name: The name of the folder.
    """
    return BrowseFolder(
        item_id=path,
        provider=provider.instance_id,
        path=f"{provider.instance_id}://{path}",
        name=name,
        media_type=MediaType.FOLDER,
    )


def _artist_of(data: dict[str, Any]) -> dict[str, Any] | None:
    """Return the artist of a release that carries it as flat fields."""
    if data.get("artist_slug"):
        return {"slug": data["artist_slug"], "name": data.get("artist_name")}
    return None


def _mapping(
    provider: RadibooProvider, item_id: str, audio_format: AudioFormat | None = None
) -> ProviderMapping:
    """Return where an item lives on this provider."""
    mapping = ProviderMapping(
        item_id=item_id,
        provider_domain=provider.domain,
        provider_instance=provider.instance_id,
    )
    if audio_format:
        mapping.audio_format = audio_format
    return mapping
