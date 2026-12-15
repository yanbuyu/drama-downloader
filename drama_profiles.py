"""Central request profiles and scoped guest-cookie helpers (GPL-3.0).

A request profile describes the wire format, not proof of registration.
Device IDs always come from the existing caller/device record. App guest
cookies are not website, account, or CDN cookies.
"""
from dataclasses import dataclass
from re import fullmatch
from urllib.parse import parse_qs, urlsplit


@dataclass(frozen=True)
class RequestProfile:
    app_id: str
    pool_app_id: str
    version_code: str
    version_name: str
    channel: str
    device_type: str
    device_brand: str
    os_version: str
    os_api: str
    user_agent: str | None
    send_guest_cookie: bool

    def version_fields(self):
        return {**dict.fromkeys(
            ("version_code", "manifest_version_code", "update_version_code", "pv_player"),
            self.version_code,
        ), "version_name": self.version_name}


SEARCH_APP = RequestProfile(
    '8662', '8662', '72232', '7.2.2.32', 'update_64',
    '25053RT47C', 'Redmi', '16', '36',
    'com.phoenix.read/72232 (Linux; U; Android 16; zh_CN; 25053RT47C; Build/BP2A.250605.031.A3)', True,
)
DIRECTORY_APP = RequestProfile(
    '1967', '1967', '65132', '6.5.1.32', 'xiaomi_1967_64',
    'FRD-AL10', 'honor', '9', '28',
    'Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36', False,
)
DETAIL_APP = RequestProfile(
    '8662', '8662', '73932', '7.3.9.32', 'xiaomi_8662_64',
    '23127PN0CC', 'Xiaomi', '14', '34',
    'com.phoenix.read/73932 (Linux; U; Android 14; zh_CN; 23127PN0CC; Build/UKQ1.230804.001; Cronet/TTNetVersion:8d40f833 2026-03-03 QuicVersion:21ac1950 2025-11-18)', True,
)
DETAIL_COMPAT = RequestProfile(
    '8662', '1967', '71332', '7.1.3.32', 'update_64',
    '25053RT47C', 'Redmi', '16', '36',
    'com.phoenix.read/71332 (Linux; U; Android 16; zh_CN; 25053RT47C; Build/BP2A.250605.031.A3; Cronet/TTNetVersion:04657795 2026-01-23 QuicVersion:c67e9834 2025-09-08)', False,
)
PLAYBACK_V5 = RequestProfile(
    '8662', '8662', '74532', '7.4.5.32', 'update_64',
    '25053RT47C', 'Redmi', '16', '36',
    'com.phoenix.read/74532 (Linux; U; Android 16; zh_CN; 25053RT47C; Build/BP2A.250605.031.A3; Cronet/TTNetVersion:8d40f833 2026-03-03 QuicVersion:21ac1950 2025-11-18)', False,
)

# Only first-party app API hosts used by the authenticated guest-cookie paths.
# Web search, website detail, CDN and arbitrary fallback URLs are not in scope.
_GUEST_HOSTS = frozenset({
    "api5-normal-sinfonlinea.fqnovel.com",
    "api5-normal-sinfonlineb.fqnovel.com",
})
_COOKIE_FIELDS = (
    ("store-region", "store_region"),
    ("store-region-src", "store_region_src"),
    ("ttreq", "ttreq"),
)


def _cookie_value(value):
    text = str(value or "")
    # RFC 6265 cookie-octet; never allow delimiters, spaces or header controls.
    return text if fullmatch(r"[\x21\x23-\x2b\x2d-\x3a\x3c-\x5b\x5d-\x7e]+", text) else ""


def registered_cookie_fields(jar, install_id):
    """Keep only the registration response's expected device cookie fields."""
    def read(name):
        if jar is None:
            return ""
        try:
            return _cookie_value(jar.get(name))
        except (AttributeError, TypeError, RuntimeError):
            return ""
    cookie_install_id = read("install_id")
    if cookie_install_id and cookie_install_id != str(install_id):
        return {key: "" for _, key in _COOKIE_FIELDS}
    return {key: read(name) for name, key in _COOKIE_FIELDS}


def guest_cookie_header(url, device, *, enabled):
    if not enabled:
        return ""
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.netloc.lower() not in _GUEST_HOSTS):
        return ""
    if str(device.get("app_id", "8662")) != "8662":
        return ""
    iid = str(device.get("install_id") or "")
    ttreq = _cookie_value(device.get("ttreq"))
    if not fullmatch(r"[1-9][0-9]{0,29}", iid) or not ttreq:
        return ""
    fields_from_url = parse_qs(parsed.query, keep_blank_values=True)
    for key, expected in (("iid", iid), ("device_id", str(device.get("device_id") or ""))):
        if key in fields_from_url and fields_from_url[key] != [expected]:
            return ""
    fields = [(name, _cookie_value(device.get(key))) for name, key in _COOKIE_FIELDS]
    fields.insert(2, ("install_id", iid))
    return "; ".join(f"{name}={value}" for name, value in fields if value)
