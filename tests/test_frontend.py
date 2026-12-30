"""Static checks of the frontend that need no browser."""

import json
import re
from pathlib import Path

STATIC = Path(__file__).parent.parent / "trailbook" / "static"


def test_every_text_the_app_asks_for_is_translated():
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    # t("key") and th("key") with a literal key; keys built at run time (`goals.left_${period}`) are
    # checked by their prefix below
    keys = set(re.findall(r"\bth?\(\s*\"([a-z0-9_.]+)\"", source))
    assert len(keys) > 300
    for lang in ("en", "pl"):
        strings = json.loads((STATIC / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
        missing = sorted(k for k in keys if k not in strings)
        assert not missing, f"{lang}.json lacks {missing}"
        prefixes = set(re.findall(r"\bth?\(\s*`([a-z0-9_.]+)\$\{", source))
        for prefix in prefixes:
            assert any(k.startswith(prefix) for k in strings), f"{lang}.json has nothing for {prefix}…"


def test_the_helpers_module_is_served(client):
    response = client.get("/static/format.js")
    assert response.status_code == 200 and "export function parseDuration" in response.text
    assert "javascript" in response.headers["content-type"]


def test_map_tiles_are_requested_with_a_referer():
    # the page sends "Referrer-Policy: same-origin"; OpenStreetMap answers "403 Access blocked" without one
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    layers = re.findall(r"L\.tileLayer\(.*?\}\)", source, re.S)
    assert layers and all('referrerPolicy: "strict-origin"' in layer for layer in layers)
