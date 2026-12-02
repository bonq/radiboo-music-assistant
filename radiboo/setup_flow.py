"""Setup flow for radi.boo: sign in on radi.boo in the browser, like the radi.boo apps do."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING
from urllib.parse import urlencode

from music_assistant_models.config_entries import ConfigEntry, ConfigValueOption
from music_assistant_models.enums import ConfigEntryType
from music_assistant_models.errors import MusicAssistantError

from music_assistant.models.setup_flow import SetupFlowError

from . import CONF_SERVER, CONF_TOKEN
from .api import DEFAULT_SERVER, SERVERS, RadibooClient, pkce_pair, server_urls

if TYPE_CHECKING:
    from music_assistant.models.setup_flow import SetupSession

# the sign-in page stays open for this long
SIGN_IN_TIMEOUT = 10 * 60

CONF_ENTRY_SERVER = ConfigEntry(
    key=CONF_SERVER,
    type=ConfigEntryType.STRING,
    required=True,
    default_value=DEFAULT_SERVER,
    options=[ConfigValueOption(server) for server in SERVERS],
    advanced=True,
)


async def run_setup(session: SetupSession) -> None:
    """
    Run the radi.boo setup flow.

    Opens the Music Assistant sign-in page of radi.boo, which sends the browser back to this
    flow with a one-time code, swaps that for a session token and stores it.

    :param session: The setup session driving the flow.
    """
    errors: dict[str, str | SetupFlowError] | None = None
    server = str(session.context.setup_data.get(CONF_SERVER) or DEFAULT_SERVER)
    while True:
        values = await session.form(
            [replace(CONF_ENTRY_SERVER, value=server)],
            step_id="user",
            errors=errors,
        )
        server = str(values.get(CONF_SERVER) or DEFAULT_SERVER)
        site_url, api_url = server_urls(server)
        verifier, challenge = pkce_pair()
        query = urlencode({"c": challenge, "cb": session.callback_url})
        params = await session.external(
            f"{site_url}/music-assistant?{query}", step_id="auth", expires_in=SIGN_IN_TIMEOUT
        )
        if not (code := params.get("code")):
            errors = {"base": "sign_in_failed"}
            continue
        client = RadibooClient(session.mass.http_session, api_url)
        try:
            token = await client.exchange_code(code, verifier)
        except MusicAssistantError as err:
            errors = {"base": str(err)}
            continue
        try:
            await session.finish({CONF_SERVER: server, CONF_TOKEN: token})
        except SetupFlowError as err:
            errors = {"base": err}
        else:
            return
