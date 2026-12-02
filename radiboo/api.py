"""A small client for the radi.boo API, which the radi.boo apps use too."""

from __future__ import annotations

import base64
import hashlib
import secrets
from typing import TYPE_CHECKING, Any

from aiohttp import ClientError, ClientTimeout
from music_assistant_models.errors import (
    LoginFailed,
    MediaNotFoundError,
    ResourceTemporarilyUnavailable,
)

from music_assistant.helpers.throttle_retry import Throttler

if TYPE_CHECKING:
    from aiohttp import ClientSession

# the site people sign in on and the API it talks to, per server
SERVERS = {
    "radi.boo": ("https://radi.boo", "https://api.radi.boo"),
    "staging.radi.boo": ("https://staging.radi.boo", "https://staging-api.radi.boo"),
}
DEFAULT_SERVER = "radi.boo"
PLATFORM = "musicassistant"
DEVICE_NAME = "Music Assistant"
TIMEOUT = ClientTimeout(total=20)


def server_urls(server: str) -> tuple[str, str]:
    """
    Return the (site, api) base URLs of a radi.boo server.

    :param server: A key of SERVERS; anything else falls back to the production server.
    """
    return SERVERS.get(server, SERVERS[DEFAULT_SERVER])


def pkce_pair() -> tuple[str, str]:
    """Return a new (verifier, challenge) pair for the app sign-in handoff."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return verifier, challenge


class RadibooError(Exception):
    """An error answer of the radi.boo API."""

    def __init__(self, status: int, code: str) -> None:
        """
        Initialize the error.

        :param status: The HTTP status of the answer.
        :param code: The error code the API gave, such as not_found.
        """
        super().__init__(f"radi.boo answered {status} {code}")
        self.status = status
        self.code = code


class RadibooClient:
    """Talks to the radi.boo API as one signed-in account."""

    def __init__(self, session: ClientSession, api_url: str, token: str | None = None) -> None:
        """
        Initialize the client.

        :param session: The shared aiohttp session of the server.
        :param api_url: The base URL of the API, without a trailing slash.
        :param token: The session token of the account, when signed in.
        """
        self._session = session
        self.api_url = api_url
        self._token = token
        # the apps make a handful of requests per screen; this leaves room for that and no more
        self._throttler = Throttler(rate_limit=8, period=1)

    async def exchange_code(self, code: str, verifier: str) -> str:
        """
        Swap a one-time sign-in code for a session token.

        :param code: The code the sign-in page passed back.
        :param verifier: The PKCE verifier of the challenge the sign-in page got.
        """
        data = await self.request(
            "POST", "/auth/app/exchange", {"code": code, "verifier": verifier}
        )
        token = data.get("token")
        if not isinstance(token, str) or not token:
            raise LoginFailed("radi.boo gave no session token")
        self._token = token
        return token

    async def get(self, path: str, params: dict[str, str | int] | None = None) -> dict[str, Any]:
        """
        Return the JSON answer of a GET request.

        :param path: The API path, starting with a slash.
        :param params: Optional query parameters.
        """
        return await self.request("GET", path, params=params)

    async def request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        params: dict[str, str | int] | None = None,
    ) -> dict[str, Any]:
        """
        Send a request to the API and return its JSON answer.

        :param method: The HTTP method.
        :param path: The API path, starting with a slash.
        :param body: Optional JSON body.
        :param params: Optional query parameters.
        """
        headers = {"X-Radiboo-Platform": PLATFORM, "X-Radiboo-Device": DEVICE_NAME}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        await self._throttler.acquire()
        try:
            async with self._session.request(
                method,
                f"{self.api_url}{path}",
                json=body,
                params=params,
                headers=headers,
                timeout=TIMEOUT,
            ) as response:
                data = (
                    await response.json(content_type=None) if response.content_length != 0 else {}
                )
                status = response.status
        except (ClientError, TimeoutError, ValueError) as err:
            raise ResourceTemporarilyUnavailable(f"radi.boo can not be reached: {err}") from err
        if status < 400:
            return data if isinstance(data, dict) else {}
        code = str(data.get("error", "error")) if isinstance(data, dict) else "error"
        if status == 401:
            raise LoginFailed("The radi.boo sign-in has ended, sign in again")
        if status == 403 and (code.startswith("account_") or code == "onboarding_required"):
            raise LoginFailed(f"radi.boo refused the account: {code}")
        if status == 404:
            raise MediaNotFoundError(f"Not found on radi.boo: {path}")
        if status == 429 or status >= 500:
            raise ResourceTemporarilyUnavailable(f"radi.boo is busy ({status})", backoff_time=30)
        raise RadibooError(status, code)
