"""
radi.boo music source for Music Assistant.

radi.boo is a radio and streaming service for AI-generated music. This provider signs in with a
radi.boo account (the setup opens radi.boo in the browser, like the radi.boo apps do) and offers
its Style Stations and Mood Channels as endless dynamic playlists, the listener's likes, saved
releases and playlists as their library, plus search, artists and releases.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from music_assistant_models.enums import MediaType, ProviderFeature, StreamType
from music_assistant_models.errors import LoginFailed, MediaNotFoundError
from music_assistant_models.media_items import (
    Album,
    Artist,
    BrowseFolder,
    ItemMapping,
    MediaItemType,
    Playlist,
    RecommendationFolder,
    SearchResults,
    Track,
    UniqueList,
)
from music_assistant_models.streamdetails import StreamDetails

from music_assistant.controllers.cache import use_cache
from music_assistant.models.music_provider import MusicProvider

from .api import DEFAULT_SERVER, RadibooClient, server_urls
from .parsers import (
    STATION_CHANNEL,
    STATION_MIX,
    STATION_STYLE,
    STREAM_FORMAT,
    folder,
    parse_album,
    parse_artist,
    parse_playlist,
    parse_station,
    parse_track,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Sequence

    from music_assistant_models.config_entries import ConfigEntry, ProviderConfig
    from music_assistant_models.provider import ProviderManifest

    from music_assistant.mass import MusicAssistant
    from music_assistant.models import ProviderInstanceType

CONF_SERVER = "server"
CONF_TOKEN = "token"  # noqa: S105 - the name of a setting, not a secret

SUPPORTED_FEATURES = {
    ProviderFeature.BROWSE,
    ProviderFeature.SEARCH,
    ProviderFeature.RECOMMENDATIONS,
    ProviderFeature.LIBRARY_TRACKS,
    ProviderFeature.LIBRARY_TRACKS_EDIT,
    ProviderFeature.LIBRARY_ALBUMS,
    ProviderFeature.LIBRARY_ALBUMS_EDIT,
    ProviderFeature.LIBRARY_PLAYLISTS,
    ProviderFeature.ARTIST_ALBUMS,
    ProviderFeature.ARTIST_TRACKS,
    ProviderFeature.ARTIST_TOPTRACKS,
    ProviderFeature.SIMILAR_TRACKS,
}

# a song counts as skipped when it stopped this many seconds or more before its end
SKIP_MARGIN = 2
# recommendation rows, from the listener's radi.boo home
ROW_CHANNELS = "mood_channels"
ROW_STATIONS = "style_stations"
ROW_RELEASES = "new_releases"
ROW_ARTISTS = "artists"


async def setup(
    mass: MusicAssistant, manifest: ProviderManifest, config: ProviderConfig
) -> ProviderInstanceType:
    """Initialize the provider for one radi.boo account."""
    return RadibooProvider(mass, manifest, config, SUPPORTED_FEATURES)


class RadibooProvider(MusicProvider):
    """Music from radi.boo, played with the listener's own account."""

    _client: RadibooClient
    api_url: str

    @property
    def is_streaming_provider(self) -> bool:
        """Return True: the catalogue of radi.boo is far more than the listener's library."""
        return True

    async def get_config_entries(self) -> tuple[ConfigEntry, ...]:
        """Return the settings of the provider: everything is set up by the sign-in."""
        return ()

    async def handle_async_init(self) -> None:
        """Connect to radi.boo with the account the setup signed in with."""
        token = self.get_setup_value(CONF_TOKEN)
        if not token:
            raise LoginFailed("Sign in to radi.boo again")
        _, self.api_url = server_urls(str(self.get_setup_value(CONF_SERVER, DEFAULT_SERVER)))
        self._client = RadibooClient(self.mass.http_session, self.api_url, str(token))
        me = await self._client.get("/me")
        self._user_id = str((me.get("user") or {}).get("id") or "")

    async def search(
        self, search_query: str, media_types: list[MediaType], limit: int = 5
    ) -> SearchResults:
        """
        Search radi.boo for songs, artists, releases and Style Stations.

        :param search_query: The text to search for.
        :param media_types: The media types to include.
        :param limit: The maximum number of items per media type.
        """
        result = SearchResults()
        if len(search_query.strip()) < 2:
            return result
        data = await self._client.get("/search", {"q": search_query.strip()[:80]})
        if MediaType.TRACK in media_types:
            result.tracks = [parse_track(self, song) for song in data.get("songs", [])[:limit]]
        if MediaType.ARTIST in media_types:
            result.artists = [parse_artist(self, a) for a in data.get("artists", [])[:limit]]
        if MediaType.ALBUM in media_types:
            result.albums = [parse_album(self, r) for r in data.get("releases", [])[:limit]]
        if MediaType.PLAYLIST in media_types:
            result.playlists = [
                parse_station(
                    self, f"{STATION_STYLE}{s['slug']}", s["name"], f"/art/style/{s['slug']}.png"
                )
                for s in data.get("styles", [])[:limit]
            ]
        return result

    async def get_library_tracks(self) -> AsyncGenerator[Track]:
        """Return the songs the listener likes."""
        data = await self._client.get("/me/likes")
        for song in data.get("songs", []):
            yield parse_track(self, song)

    async def get_library_albums(self) -> AsyncGenerator[Album]:
        """Return the releases the listener saved."""
        data = await self._client.get("/me/saved-releases")
        for release in data.get("releases", []):
            yield parse_album(self, release)

    async def get_library_playlists(self) -> AsyncGenerator[Playlist]:
        """Return the listener's own playlists and the ones they joined."""
        data = await self._client.get("/me/playlists")
        for playlist in data.get("playlists", []):
            yield parse_playlist(self, playlist)

    async def library_add(self, item: MediaItemType) -> bool:
        """
        Like a song or save a release on radi.boo.

        :param item: The track or album to add.
        """
        if item.media_type == MediaType.TRACK:
            await self._client.request("PUT", f"/me/likes/{item.item_id}")
            return True
        if item.media_type == MediaType.ALBUM:
            await self._client.request("PUT", f"/me/saved-releases/{item.item_id}")
            return True
        return False

    async def library_remove(self, prov_item_id: str, media_type: MediaType) -> bool:
        """
        Unlike a song or unsave a release on radi.boo.

        :param prov_item_id: The radi.boo id of the song or release.
        :param media_type: The media type of the item.
        """
        if media_type == MediaType.TRACK:
            await self._client.request("DELETE", f"/me/likes/{prov_item_id}")
            return True
        if media_type == MediaType.ALBUM:
            await self._client.request("DELETE", f"/me/saved-releases/{prov_item_id}")
            return True
        return False

    @use_cache(3600 * 24)
    async def get_artist(self, prov_artist_id: str) -> Artist:
        """Return the artist with the given slug."""
        data = await self._client.get(f"/artists/{prov_artist_id}")
        return parse_artist(self, data["artist"])

    @use_cache(3600 * 6, allow_expired_cache=True)
    async def get_artist_albums(self, prov_artist_id: str) -> list[Album]:
        """Return the releases of the artist with the given slug."""
        data = await self._client.get(f"/artists/{prov_artist_id}")
        artist = data["artist"]
        owner = {"slug": artist["slug"], "name": artist["name"]}
        return [
            parse_album(self, {**release, "artist": release.get("artist") or owner})
            for release in artist.get("releases", [])[:100]
        ]

    @use_cache(3600 * 6, allow_expired_cache=True)
    async def get_artist_tracks(self, prov_artist_id: str) -> list[Track]:
        """Return the songs of the artist with the given slug."""
        data = await self._client.get(f"/artists/{prov_artist_id}/songs")
        return [parse_track(self, song) for song in data.get("songs", [])]

    @use_cache(3600 * 6, allow_expired_cache=True)
    async def get_artist_toptracks(self, prov_artist_id: str) -> list[Track]:
        """Return the most played songs of the artist with the given slug."""
        data = await self._client.get(f"/artists/{prov_artist_id}")
        return [parse_track(self, song) for song in data["artist"].get("topSongs", [])]

    @use_cache(3600 * 24)
    async def get_album(self, prov_album_id: str) -> Album:
        """Return the release with the given id."""
        data = await self._client.get(f"/releases/{prov_album_id}")
        return parse_album(self, data["release"])

    @use_cache(3600 * 6, allow_expired_cache=True)
    async def get_album_tracks(self, prov_album_id: str) -> list[Track]:
        """Return the songs of the release with the given id."""
        data = await self._client.get(f"/releases/{prov_album_id}")
        return [
            parse_track(self, song, position)
            for position, song in enumerate(data["release"].get("songs", []), start=1)
        ]

    @use_cache(3600 * 24)
    async def get_track(self, prov_track_id: str) -> Track:
        """Return the song with the given id."""
        data = await self._client.get(f"/songs/{prov_track_id}")
        return parse_track(self, data["song"])

    async def get_playlist(self, prov_playlist_id: str) -> Playlist:
        """Return the playlist or station with the given id."""
        if station := await self._station(prov_playlist_id):
            return station
        data = await self._client.get(f"/playlists/{prov_playlist_id}")
        return parse_playlist(self, data["playlist"])

    async def get_playlist_tracks(self, prov_playlist_id: str, page: int = 0) -> list[Track]:
        """
        Return the songs of a playlist, or a fresh run of songs of a station.

        :param prov_playlist_id: The playlist or station id.
        :param page: The page to return; radi.boo answers with everything on the first page.
        """
        if page > 0:
            return []
        if path := self._station_path(prov_playlist_id):
            data = await self._client.get(path)
            songs = data.get("songs", [])
        else:
            data = await self._client.get(f"/playlists/{prov_playlist_id}")
            songs = data["playlist"].get("songs", [])
        return [parse_track(self, song, position) for position, song in enumerate(songs, start=1)]

    async def get_similar_tracks(self, prov_track_id: str, limit: int = 25) -> list[Track]:
        """
        Return a run of songs close to the given one, from its radi.boo song radio.

        :param prov_track_id: The id of the song to start from.
        :param limit: The maximum number of songs.
        """
        data = await self._client.get(f"/stations/radio/{prov_track_id}")
        return [
            parse_track(self, song)
            for song in data.get("songs", [])
            if str(song.get("id")) != prov_track_id
        ][:limit]

    async def get_stream_details(self, item_id: str, media_type: MediaType) -> StreamDetails:
        """Return how the server gets the audio of a song."""
        song = await self.get_track(item_id)
        data = await self._client.get(f"/songs/{item_id}/stream")
        if not data.get("url"):
            raise MediaNotFoundError(f"Song {item_id} has no audio")
        return StreamDetails(
            provider=self.instance_id,
            item_id=item_id,
            audio_format=STREAM_FORMAT,
            media_type=MediaType.TRACK,
            stream_type=StreamType.HTTP,
            path=str(data["url"]),
            duration=song.duration or None,
            allow_seek=True,
            can_seek=True,
            # the signed address stays valid for at least a day
            expiration=3600 * 12,
        )

    async def on_streamed(self, streamdetails: StreamDetails) -> None:
        """
        Report the play to radi.boo, as the radi.boo apps do when a song ends.

        :param streamdetails: What get_stream_details returned for the song.
        """
        seconds = streamdetails.seconds_streamed or 0
        if seconds < 1:
            return
        played = seconds + (streamdetails.seek_position or 0)
        skipped = (
            bool(streamdetails.duration) and played < (streamdetails.duration or 0) - SKIP_MARGIN
        )
        await self._client.request(
            "POST",
            "/plays",
            {"songId": streamdetails.item_id, "ms": round(seconds * 1000), "skipped": skipped},
        )

    async def browse(self, path: str) -> Sequence[MediaItemType | ItemMapping | BrowseFolder]:
        """
        Browse the stations of radi.boo and the listener's library.

        :param path: The path to browse, such as radiboo--abc://stations/electronic.
        """
        parts = [part for part in path.split("://", 1)[1].split("/") if part]
        if not parts:
            return [
                folder(self, "channels", "Mood Channels"),
                folder(self, "stations", "Style Stations"),
                parse_station(self, STATION_MIX, "Your mix", f"/art/mix/{self._user_id}.png"),
                *await super().browse(path),
            ]
        if parts[0] == "channels":
            return await self._channel_stations()
        if parts[0] == "stations":
            return await self._style_folders(parts[1] if len(parts) > 1 else None)
        return await super().browse(path)

    async def get_recommendations(self) -> list[RecommendationFolder]:
        """Return the rows of the listener's radi.boo home, without their items."""
        return [
            self._row(ROW_CHANNELS, "Mood Channels", "mdi-radio"),
            self._row(ROW_STATIONS, "Style Stations", "mdi-radio-tower"),
            self._row(ROW_RELEASES, "New releases", "mdi-album"),
            self._row(ROW_ARTISTS, "Artists", "mdi-account-music"),
        ]

    async def get_recommendation_items(
        self, item_id: str
    ) -> UniqueList[MediaItemType | ItemMapping | BrowseFolder]:
        """
        Return the items of one row of the listener's radi.boo home.

        :param item_id: The id of the row, as get_recommendations gave it.
        """
        home = await self._home()
        items: list[MediaItemType | ItemMapping | BrowseFolder] = []
        if item_id == ROW_CHANNELS:
            items = [
                parse_station(self, f"{STATION_CHANNEL}{c['slug']}", c["name"], _channel_art(c))
                for c in home.get("channels", [])
            ]
            items.insert(
                0, parse_station(self, STATION_MIX, "Your mix", f"/art/mix/{self._user_id}.png")
            )
        elif item_id == ROW_STATIONS:
            items = [
                parse_station(
                    self, f"{STATION_STYLE}{s['slug']}", s["name"], f"/art/style/{s['slug']}.png"
                )
                for s in home.get("stations", [])
            ]
        elif item_id == ROW_RELEASES:
            items = [parse_album(self, r) for r in home.get("releases", [])]
        elif item_id == ROW_ARTISTS:
            items = [parse_artist(self, a) for a in home.get("artists", [])]
        return UniqueList(items)

    @use_cache(600)
    async def _home(self) -> dict[str, Any]:
        """Return the listener's radi.boo home."""
        return await self._client.get("/home")

    @use_cache(3600)
    async def _channels(self) -> list[dict[str, Any]]:
        """Return the Mood Channels on air."""
        data = await self._client.get("/channels")
        auto = data.get("auto") or {}
        return [*data.get("curated", []), *(c for group in auto.values() for c in group)]

    @use_cache(3600)
    async def _styles(self) -> list[dict[str, Any]]:
        """Return the style archive: families with their styles nested."""
        data = await self._client.get("/archive/styles")
        families: list[dict[str, Any]] = data.get("families", [])
        return families

    async def _channel_stations(self) -> list[MediaItemType | ItemMapping | BrowseFolder]:
        """Return the Mood Channels on air as stations."""
        return [
            parse_station(self, f"{STATION_CHANNEL}{c['slug']}", c["name"], _channel_art(c))
            for c in await self._channels()
            if c.get("onAir", True)
        ]

    async def _style_folders(
        self, family_slug: str | None
    ) -> list[MediaItemType | ItemMapping | BrowseFolder]:
        """
        Return the style families, or the Style Stations of one family.

        :param family_slug: The family to open, or None for the list of families.
        """
        families = await self._styles()
        if family_slug is None:
            return [
                folder(self, f"stations/{f['slug']}", f["name"])
                for f in families
                if f.get("total", 0) >= STATION_MIN_SONGS
            ]
        family = next((f for f in families if f["slug"] == family_slug), None)
        if family is None:
            return []
        styles = [family, *family.get("children", [])]
        return [
            parse_station(
                self, f"{STATION_STYLE}{s['slug']}", s["name"], f"/art/style/{s['slug']}.png"
            )
            for s in styles
            if s.get("total", s.get("songs", 0)) >= STATION_MIN_SONGS
        ]

    async def _station(self, station_id: str) -> Playlist | None:
        """Return the station with the given id, or None when the id is not a station."""
        if station_id == STATION_MIX:
            return parse_station(self, STATION_MIX, "Your mix", f"/art/mix/{self._user_id}.png")
        if station_id.startswith(STATION_STYLE):
            slug = station_id.removeprefix(STATION_STYLE)
            for family in await self._styles():
                for style in [family, *family.get("children", [])]:
                    if style["slug"] == slug:
                        return parse_station(
                            self, station_id, style["name"], f"/art/style/{slug}.png"
                        )
            raise MediaNotFoundError(f"Style Station {slug} not found")
        if station_id.startswith(STATION_CHANNEL):
            slug = station_id.removeprefix(STATION_CHANNEL)
            for channel in await self._channels():
                if channel["slug"] == slug:
                    return parse_station(self, station_id, channel["name"], _channel_art(channel))
            raise MediaNotFoundError(f"Mood Channel {slug} not found")
        return None

    def _station_path(self, station_id: str) -> str | None:
        """Return the API path that plays a station, or None when the id is not a station."""
        if station_id == STATION_MIX:
            return "/stations/mix/me"
        if station_id.startswith(STATION_STYLE):
            return f"/stations/style/{station_id.removeprefix(STATION_STYLE)}"
        if station_id.startswith(STATION_CHANNEL):
            return f"/stations/channel/{station_id.removeprefix(STATION_CHANNEL)}"
        return None

    def _row(self, item_id: str, name: str, icon: str) -> RecommendationFolder:
        """Return the descriptor of a recommendation row."""
        return RecommendationFolder(
            item_id=item_id,
            provider=self.instance_id,
            name=name,
            translation_key=item_id,
            icon=icon,
        )


# a Style Station plays once a style has this many songs, as on radi.boo
STATION_MIN_SONGS = 25


def _channel_art(channel: dict[str, Any]) -> str:
    """Return the API path of a Mood Channel's tile art."""
    return f"/art/channel/{channel['slug']}.png"
