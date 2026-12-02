"""Tests of the provider, loaded by a real server."""

from urllib.parse import parse_qs, urlparse

from music_assistant_models.enums import FlowStepType, ProviderTier

from music_assistant.mass import MusicAssistant
from tests import DOMAIN


async def test_provider_loads(mass: MusicAssistant) -> None:
    """The server loads the provider from this repository as a community provider."""
    assert mass.get_provider_manifest(DOMAIN).tier == ProviderTier.COMMUNITY


async def test_setup_sends_to_radiboo_sign_in(mass: MusicAssistant) -> None:
    """The setup opens the Music Assistant sign-in page of radi.boo with a challenge and callback."""
    step = await mass.config.setup_provider(DOMAIN)
    assert step.type == FlowStepType.FORM
    step = await mass.config.submit_setup_flow(step.flow_id, {"server": "radi.boo"})
    assert step.type == FlowStepType.EXTERNAL
    assert step.url
    url = urlparse(step.url)
    assert (url.scheme, url.netloc, url.path) == ("https", "radi.boo", "/music-assistant")
    query = parse_qs(url.query)
    assert len(query["c"][0]) == 43
    assert "/setup_flow/callback/" in query["cb"][0]
    await mass.config.abort_setup_flow(step.flow_id)
