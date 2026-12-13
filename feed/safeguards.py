"""Provider safeguards the feed keeps from Wizard Signal's connectors.py (wizard-signal#22 review):

 * `_public_host`: a user-supplied host (a Mastodon server, a Bluesky PDS) must resolve only to public addresses.
 * `_apify_json`: Apify calls carry the token as a Bearer header (never in the URL), and errors never echo a secret.
The Apify charge cap (`maxTotalChargeUsd`) is set by socialfeed._apify.
"""
from __future__ import annotations

import ipaddress
import os
import re
import socket
from typing import Any

try:
    import requests
except ImportError:  # the stock Python image of an installed Wizard
    import httplite as requests


class ConnectorError(RuntimeError):
    """A descriptive provider failure with secrets and untrusted bulk removed."""


def _safe_error(prefix: str, exc: BaseException | str) -> ConnectorError:
    text = str(exc).replace("\n", " ")
    for name in ("SOCIALDATA_API_KEY", "APIFY_TOKEN", "YOUTUBE_API_KEY", "TYPESAFE_API_KEY"):
        value = os.environ.get(name)
        if value:
            text = text.replace(value, "[redacted]")
    text = re.sub(r"(?i)(bearer|apikey|token)[=: ]+[^ ,;]+", r"\1=[redacted]", text)
    return ConnectorError(f"{prefix}: {text[:360]}")


def _public_host(host: str) -> None:
    if not host or host.lower() == "localhost":
        raise ConnectorError("URL host is not public")
    try:
        records = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise _safe_error("URL DNS lookup failed", exc)
    addresses = {row[4][0].split("%")[0] for row in records}
    if not addresses:
        raise ConnectorError("URL DNS lookup returned no addresses")
    for raw in addresses:
        try:
            ip = ipaddress.ip_address(raw)
        except ValueError as exc:
            raise _safe_error("URL DNS returned an invalid address", exc)
        if not ip.is_global:
            raise ConnectorError("URL host resolves to a non-public address")


def _apify_json(method: str, url: str, token: str, body: dict[str, Any] | None = None) -> Any:
    try:
        response = requests.request(method, url, headers={"Authorization": "Bearer " + token,
                                                          "Content-Type": "application/json"}, json=body, timeout=120)
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise _safe_error("Apify request failed", exc)
    if response.status_code >= 300:
        message = payload.get("error") if isinstance(payload, dict) else "invalid response"
        raise ConnectorError(f"Apify HTTP {response.status_code}: {str(message)[:260]}")
    return payload
