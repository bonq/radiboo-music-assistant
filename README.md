# radi.boo for Music Assistant

Play [radi.boo](https://radi.boo), the radio for AI-generated music, on your speakers with
[Music Assistant](https://music-assistant.io).

- **Style Stations** and **Mood Channels** play as endless stations, like on radi.boo.
- **Your mix**, your liked songs, saved releases and playlists.
- Search, artists and releases. Liking a song or saving a release in Music Assistant does the same
  on radi.boo.
- Plays count on radi.boo like plays in the radi.boo apps.

## Install

1. In Music Assistant, open **Settings > Marketplace**, turn on the community catalog and install
   **radi.boo**.
2. Add it under **Settings > Music sources**. A radi.boo window opens: sign in and tap **Connect**.

A free radi.boo account is enough. Music Assistant shows up as a session in your radi.boo account
settings, where you can sign it out.

## Support

Open an issue in this repository.

## Development

The provider lives in [`radiboo/`](radiboo). It talks to the same API as the radi.boo apps and
signs in with the same one-time code handoff (PKCE), returned to Music Assistant's setup flow.

```sh
uv sync
uv run pytest
scripts/run.sh   # a Music Assistant server with this provider, on http://localhost:8095
```

The **Server** setting under the advanced options switches to radi.boo's staging server.

## Licence

Apache-2.0.
