#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""红果TV (N3urda/hongguoTV) 搜索功能完整 Python 移植 (GPL-3.0)。

移植自 https://github.com/N3urda/hongguoTV kotlin-tv/core:
- Signer.kt + AesV3.kt + VendorConstants.kt (App 搜索 V3 签名)
- SearchPayload.kt (App 搜索结果解析、lynx_data 展开、标题清洗与相关性排序)
- ContentRepository.kt (appSearch / websiteSearch / searchAll / search / searchSuggestions)
"""
from __future__ import annotations

import base64
import hashlib
import html as _html
import json
import re
import secrets
import struct
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import requests

from drama_sign import MASK32, ladon, sm3
from drama_v5_tables import HASH_TABLE
from drama_profiles import DETAIL_COMPAT, SEARCH_APP, guest_cookie_header

SITE_ORIGIN = "https://hongguoduanju.com"
APP_SEARCH_URL = "https://api5-normal-sinfonlinea.fqnovel.com/reading/bookapi/search/tab/v"
WEB_SEARCH_URL = f"{SITE_ORIGIN}/api/search/result"
SUGGESTION_URL = f"{SITE_ORIGIN}/incent_resource/suggestion"

VIDEO_UA = DETAIL_COMPAT.user_agent
APP_UA = SEARCH_APP.user_agent

DEFAULT_DEVICE_VALUES = {
    "iid": "1905892595382586",
    "device_id": "1905892595378490",
    "ac": "wifi",
    "channel": "update_64",
    "aid": "8662",
    "app_name": "novelread",
    "version_code": "71332",
    "version_name": "7.1.3.32",
    "device_platform": "android",
    "os": "android",
    "ssmix": "a",
    "device_type": "25053RT47C",
    "device_brand": "Redmi",
    "language": "zh",
    "os_api": "36",
    "os_version": "16",
    "manifest_version_code": "71332",
    "resolution": "1280*2772",
    "dpi": "520",
    "update_version_code": "71332",
    "host_abi": "arm64-v8a",
    "dragon_device_type": "phone",
    "pv_player": "71332",
    "compliance_status": "0",
    "need_personal_recommend": "1",
    "player_so_load": "1",
    "is_android_pad_screen": "0",
}

V3_SBOX = base64.b64decode(
    "+n0Ia5xZs0sEXznQOEqRmQBnpiCf9U2Ccybu3xhmgzOAAxn72f6uqqmwUsYL83klTni0NqxdGieeiNu9PGPsSRXBMB/cuFbUbM3KCUPINaPvHvSW0vwOcnuUhNHqRVpiAj/TEoE0K91+5ijypUYTATsh9mE3KSoN7Yyvv51cuyR2D3XkU4nhmI2xmmVwT1RMWKtub4sjxAcRDLrPoKSO2AU9FLLadMPX577Wf95IFj6FkKFVt3dCIsmGUC4X+WQxLJvxbRxEaOPpqJOXyzJX6+Vxaq3AzMfF/WAdoi1Hp+JRaV56zgpBtpWP97mH4DoGEIq1+FvV8LyS/3wvwugbQOwb2r26mJEMsiuDQTRn+wrYdrVGBVlhI3WQhyrjUBVMrLF5667llUcEaPCGPVGLD8qO5LlO8hKCvA7V9+8oJc9bXelqVQLhM76T5/WtnT45JKji+hdX0HoNCDDWuKON/QeaxB5uImSX0h2wv0VmP2zd2yeApxHcpsVS+MC2yFwAc2B7oBkTqsk1SEvTpM2fmfMQREBUfin0Bh+iq6EvPPavhWI2IX9e3yAas7Tm/3KEj2UmlFp36kN4x0rMLBRrxuh0U/zUHM4xcAMYjJY4MonxOl/X+alpt2M3WMI7w3HLnpIBigtNiJu7T21v4P6lSd5WFgntnMEt7oF92XzRLkJbTcGmXepE/UVOG6E/0YnhfS+q26utWcuxzpooyeD2cDlK1/8w9d28VzsRjbLuALbmGlp8+d7EzS6Au7lMpZ+ECMZvQmzwJ+eLOpxR+2chdUExp8ogQyq3v9l68rX4jCwjg0+PYKAEEzcU4wHFY2ZcdIHfWL1okD3SszT0GZMyKdZJrg1L2AeerB4tC0C4crp2EHGo5FYdSP7lwkeR2ocmnR+Ia8CYviUJlzOjhRZef9xuVOn3qcjow3fQgivsAmKKkg4+sA8F8/GWeDiGNhg8JM8KtFPMYWWkx5TVFX5t73kiNRJqjlIGVXtGZFCV4gzt0xcDopuZ6xz8r9Rzafpf9ywev8jh8592gHFIqpStZPuJxmDDMrNN0uBE3V+oscdoIzTJbRJ/t+sVvqnReJOgDJKk10fjisJwqyZBmnmn2BSFj8BvVtCMEbkuPOKdzw7eA11GPs04Qw8zWtkaZWwiO/wwpojqN6K0jY5RnNZA7vn4hPSul+nKCkVnVwQvg1zVxcSCtqORmB9KrJaBbssbCQivGJVJfVTt+hYxOtq4ZvWl8f4QAQZ0zGPffCgl9s6yT4vlvIdpu4YhBwA25wtQWZsc6GJYGWHyvSdeuh3mmUI9DSq13Fsp8C1MU3tqc04/df9LoTUXVXI5INOw/e8C7Hd+5CvbkMEFnnrUUmskEw=="
)

CONTENT_TYPES = {
    "short": 11,
    "11": 11,
    "comic": 19,
    "19": 19,
}

_SEARCH_SIGN_KEY = bytes.fromhex(
    "8ebdfa3806ecc5cee79423e6029ed82540bc2218bb7eaef71cb691f7aa8aa2f5"
)
_SEARCH_AES_KEY = bytes.fromhex("f1593376766ea98d34f31b057a9d5be4")
_SEARCH_AES_IV = bytes.fromhex("1fe109a4125283f418de9e051a969e12")
_SEARCH_VERSION_BYTES = bytes.fromhex("03000000f7e85ffad7d7dc3bd62ac87057cf6118")


class SearchError(RuntimeError):
    pass


class SearchUnavailableError(SearchError):
    pass


class SearchSessionExpiredError(SearchError):
    def __init__(self, message: str = "搜索分页会话已过期，请重新搜索"):
        super().__init__(message)


class ContentHttpError(SearchError):
    def __init__(self, status_code: int, message: str = ""):
        self.status_code = status_code
        super().__init__(message or f"HTTP {status_code}")


@dataclass(frozen=True)
class SeriesItem:
    id: str
    title: str
    cover: str = ""
    intro: str = ""
    episode_label: str = ""
    subtitle: str = ""
    episodes: str = ""
    heat: str = ""
    tab: str = "综合"

    def to_dict(self) -> dict[str, str]:
        return {
            "series_id": self.id,
            "title": self.title,
            "cover": self.cover,
            "intro": self.intro,
            "episodes": self.episodes,
            "episode_label": self.episode_label,
            "subtitle": self.subtitle,
            "heat": self.heat,
            "tab": self.tab,
        }


@dataclass(frozen=True)
class SearchPage:
    items: list[SeriesItem]
    has_more: bool
    search_id: str = ""
    passback: str = ""
    next_offset: int | None = None


def _u32(x: int) -> int:
    return x & MASK32


def _le32(x: int) -> bytes:
    return struct.pack("<I", x & MASK32)


def _be32(x: int) -> bytes:
    return struct.pack(">I", x & MASK32)


def _rotl32(x: int, n: int) -> int:
    n &= 31
    x &= MASK32
    return ((x << n) | (x >> ((32 - n) & 31))) & MASK32


def _rotr32(x: int, n: int) -> int:
    return _rotl32(x, -n)


def _vint(value: int) -> bytes:
    out = bytearray()
    n = value & 0xFFFFFFFFFFFFFFFF
    while n > 127:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def _zigzag(v: int) -> int:
    return v * 2 if v >= 0 else -v * 2 - 1


def _proto(*fields: tuple[int, Any, str]) -> bytes:
    out = bytearray()
    for tag, value, typ in fields:
        if typ == "sint":
            out.extend(_vint(tag << 3))
            out.extend(_vint(_zigzag(int(value))))
        elif typ == "float":
            out.extend(_vint((tag << 3) | 5))
            out.extend(struct.pack("<f", float(value)))
        else:
            raw = value if isinstance(value, (bytes, bytearray)) else str(value).encode("utf-8")
            if raw:
                out.extend(_vint((tag << 3) | 2))
                out.extend(_vint(len(raw)))
                out.extend(raw)
    return bytes(out)


def _get_iv(initial: int, data: bytes) -> int:
    value = _u32(initial)
    for i, b in enumerate(data):
        if (i & 1) == 0:
            value = _u32((value >> 4) ^ value ^ _u32(value << 6) ^ b)
        else:
            value = _u32(~((value >> 7) ^ value ^ (b | _u32(value << 12))))
    return value


def _branch_iv(query_sm3: bytes, body_md5: bytes, ts: int) -> int:
    return _get_iv(_get_iv(_get_iv(0x20230928, query_sm3), body_md5), _le32(ts))


def _sum_md5_v3(data: bytes) -> int:
    check = 0x20220420
    for i in range(12):
        temp = _u32((check >> (3 if (i & 1) == 0 else 5)) ^ check)
        if (i & 1) == 0:
            check = _u32(data[i] ^ _u32(check << 7))
        else:
            check = _u32(~(data[i] | _u32(check << 11)))
        check = _u32(check ^ temp)
    return _u32((check | 4) ^ 0x01000000)


def hash_f13_v3(query_sm3: bytes, body_md5: bytes, ts: int) -> bytes:
    iv_val = _branch_iv(query_sm3, body_md5, ts)
    if (iv_val & 15) % 3 != 0:
        raise ValueError("Unsupported hash branch")
    index = (iv_val & 15) // 3
    iv_v1 = (0xC4A78580, 0xB3C0FD39, 0xC58C5686, 0xC9AA3BA7, 0xF5A7ADF2, 0x963C2ED1)[index]
    count = _u32(iv_v1 + ts)
    tt = [_rotr32(v, (count + 1) & 255) for v in HASH_TABLE]
    shift = (count + 2) & 7
    pad = bytes((((v | (v << 8)) >> shift) & 255) for v in (0xFA, 0x45, 0x61, 0xD7))
    data = query_sm3 + body_md5 + _le32(ts) + pad + bytes.fromhex("00000000000001a0")
    di = list(struct.unpack(">16I", data))
    for i in range(112):
        x, y = di[i + 1], di[i + 14]
        di.append(
            _u32(
                di[i]
                + di[i + 9]
                + (_rotl32(x, 14) ^ _rotl32(x, 25) ^ (x >> 3))
                + (_rotl32(y, 13) ^ _rotl32(y, 15) ^ (y >> 10))
            )
        )
    initial = [
        _rotr32(v, count)
        for v in (
            0x7ABA4FC8,
            0x67166507,
            0x6403FA00,
            0x340F512F,
            984304912,
            3005047866,
            2874125293,
            2152413264,
        )
    ]
    chosen = (
        (101, 5, 7, 6, 3, 2, 1, 0, 5, 4, 3),
        (96, 0, 6, 7, 5, 3, 2, 1, 5, 4, 4),
        (96, 7, 6, 2, 1, 4, 0, 5, 4, 3, 5),
        (99, 3, 6, 2, 4, 5, 1, 0, 0, 7, 6),
        (96, 0, 5, 6, 7, 3, 1, 2, 5, 4, 4),
        (100, 2, 0, 3, 5, 4, 6, 7, 2, 1, 5),
    )[index]
    d = initial[:]
    for i in range(chosen[0]):
        base = _u32(iv_v1 + i)
        n1 = ((d[chosen[3]] ^ d[chosen[4]]) & d[chosen[1]]) ^ d[chosen[3]]
        n2 = _rotl32(d[chosen[1]], 26) ^ _rotl32(d[chosen[1]], 21) ^ _rotl32(d[chosen[1]], 7)
        n4 = _u32(di[base & 127] + n1 + n2 + tt[base & 63] + d[chosen[5]])
        n5 = _rotl32(d[chosen[2]], 30) ^ _rotl32(d[chosen[2]], 19) ^ _rotl32(d[chosen[2]], 10)
        n6 = (d[chosen[2]] & d[chosen[6]]) | ((d[chosen[2]] | d[chosen[6]]) & d[chosen[7]])
        old = d[chosen[9]]
        d = [d[-1]] + d[:-1]
        d[chosen[10]] = _u32(n5 + n6 + n4)
        d[chosen[8]] = _u32(old + n4)
    ret = b"".join(_be32(d[i] + initial[i]) for i in range(8))
    folded = bytes(ret[i] ^ ret[i + 16] for i in range(16))
    return folded + _le32(_sum_md5_v3(folded))


def gorgon_v3(query: str, body: bytes | None, ts: int, random16: int) -> str:
    q_md5 = hashlib.md5(query.encode("utf-8")).digest()[:4]
    b_md5 = hashlib.md5(body).digest()[:4] if body is not None else bytes(4)
    inp = q_md5 + b_md5 + bytes(4) + _le32(67503104) + _be32(ts)
    key = (0x4A, 0x40, 0x16, (random16 >> 8) & 255, 0x47, 0x6C, 1, random16 & 255)
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i & 7]) & 255
        s[i] = s[j]
    j = 0
    out = bytearray(len(inp))
    for n, byte in enumerate(inp):
        i = n + 1
        j += s[i]
        y = s[j & 255]
        s[i] = y
        out[n] = byte ^ s[(y + y) & 255]
    for i in range(len(out)):
        val = ((out[i] >> 4) | (out[i] << 4)) & 255
        nxt = out[i + 1 if i + 1 < len(out) else 0]
        x = (nxt ^ val) & 255
        rev = int(f"{x:08b}"[::-1], 2)
        out[i] = (~(rev ^ 20)) & 255
    return (
        bytes.fromhex("8404")
        + bytes((random16 & 255, (random16 >> 8) & 255, 0x40, 1))
        + bytes(out)
    ).hex()


def _xmxor_v3(data: bytes, key: bytes) -> bytes:
    n = len(data)
    encoded = [0] * n
    for i, v in enumerate(data):
        at = (i * 4) & 28
        d0, d1 = key[at], key[at + 1]
        d2 = (((v << 4) | (v >> 4)) & 255) + d0
        d2 = (~d2) ^ d1
        d2 = (((d2 & 255) << 3) | ((d2 & 255) >> 5)) & 255
        d2 = (d2 + d1) & 255
        d2 = (d2 ^ d0) & 255
        encoded[n - i - 1] = (~d2) & 255
    last = encoded[-1] ^ encoded[-2]
    first = encoded[0]
    encoded[0] = ((~last) + first) & 255
    encoded[1] = ((encoded[0] ^ encoded[-1] ^ 254) + encoded[1]) & 255
    encoded[2] = (
        encoded[2] + (((last - first) ^ (((encoded[1] << 3) | (encoded[1] >> 5)) & 255)) ^ 2)
    ) & 255
    for i in range(n - 4):
        temp = (((encoded[i + 2] << 3) | (encoded[i + 2] >> 5)) & 255) ^ encoded[i + 1] ^ (i + 3)
        encoded[i + 3] = ((~temp) + encoded[i + 3]) & 255
    encoded[-1] = encoded[-1] ^ encoded[-2]
    encoded[0] = ((encoded[0] ^ encoded[1]) + sum(encoded[1:])) & 255
    return bytes(encoded)


class AesV3:
    INIT = (0xCA025DDC, 0x823DC546, 0xC9420583, 0xC298225F)
    CON = ((1, 0, 2, 3), (2, 0, 3, 1), (0, 1, 3, 2), (1, 0, 2, 3))
    ORDER = (
        (0, 9, 14, 11, 4, 13, 2, 7, 8, 1, 6, 15, 12, 5, 10, 3),
        (0, 9, 14, 15, 4, 13, 2, 7, 8, 1, 6, 3, 12, 5, 10, 11),
        (0, 9, 14, 7, 4, 13, 2, 11, 8, 1, 6, 3, 12, 5, 10, 15),
        (0, 9, 14, 11, 4, 13, 2, 7, 8, 1, 6, 15, 12, 5, 10, 3),
    )

    def __init__(self, key: bytes, ts: int):
        word = ts & 3
        initial = self.INIT[word]
        self.box = V3_SBOX[word * 256 : (word + 1) * 256]
        self.con = self.CON[word]
        self.order = self.ORDER[word]
        expanded = bytearray(struct.pack("<I", initial) * 4 + bytes(32))
        for i in range(16):
            expanded[i] ^= key[i]
        rounds = 8
        for i in range(4, 12):
            at = 4 * (i - 1)
            a, b, c, d = expanded[at : at + 4]
            if (i & 3) == 0:
                t = ((initial >> (rounds & 24)) ^ self.box[b]) & 255
                b, c, d, a = self.box[c], self.box[d], self.box[a], t
            rounds += 2
            expanded[at + 4] = a ^ expanded[at - 12]
            expanded[at + 5] = b ^ expanded[at - 11]
            expanded[at + 6] = c ^ expanded[at - 10]
            expanded[at + 7] = d ^ expanded[at - 9]
        self.keys = [expanded[i * 4 : i * 4 + 4] for i in range(12)]

    def _block(self, value: bytes) -> bytes:
        rows = [list(value[i * 4 : i * 4 + 4]) for i in range(4)]

        def add_con(offset: int):
            for i in range(4):
                for j in range(4):
                    rows[i][j] ^= self.keys[offset + i][self.con[j]]

        add_con(0)
        for rnd in (1, 2):
            for i in range(4):
                for j in range(4):
                    rows[i][j] = self.box[rows[i][j]]
            before = [r[:] for r in rows]
            for i in range(4):
                rows[i] = before[self.con[i]][:]
            flat = [v for r in rows for v in r]
            for i in range(16):
                rows[i // 4][i % 4] = flat[self.order[i]]
            if rnd == 1:
                for i in range(4):
                    old = rows[i][:]
                    rows[i] = [old[self.con[j]] for j in range(4)]

                def xt(x: int) -> int:
                    return ((x << 1) ^ (0x1B if (x & 128) else 0)) & 255

                for i in range(4):
                    t = rows[0][i] ^ rows[1][i] ^ rows[2][i] ^ rows[3][i]
                    u = rows[0][i]
                    rows[0][i] ^= t ^ xt(rows[0][i] ^ rows[1][i])
                    rows[1][i] ^= t ^ xt(rows[1][i] ^ rows[2][i])
                    rows[2][i] ^= t ^ xt(rows[2][i] ^ rows[3][i])
                    rows[3][i] ^= t ^ xt(rows[3][i] ^ u)
            add_con(rnd * 4)
        for i in range(4):
            for j in range(4):
                rows[i][j] ^= self.keys[4 + i][j]
        return bytes(v for r in rows for v in r)

    def encrypt(self, source: bytes, iv: bytes) -> bytes:
        if len(source) < 248:
            raise ValueError("V3 AES payload shorter than 248 bytes")
        wire = (5, 6, 2, 4, 3, 1, 0, 7)
        compact = (1, 6, 0, 7, 2, 4, 5, 3)
        plaintext = bytearray(32)
        for i in range(31):
            for j in range(8):
                plaintext[i] |= ((source[i * 8 + j] >> wire[j]) & 1) << compact[j]
        plaintext[31] = 1
        first = self._block(bytes(plaintext[i] ^ iv[i] for i in range(16)))
        key = first + self._block(bytes(plaintext[16 + i] ^ first[i] for i in range(16)))
        out = bytearray(source)
        for i in range(31):
            for j in range(8):
                at = i * 8 + j
                out[at] = (out[at] & ~(1 << wire[j])) | (((key[i] >> compact[j]) & 1) << wire[j])
        return bytes([key[-1]]) + bytes(out)


class AppSearchSigner:
    """Port of N3urda/hongguoTV Signer.kt (mobileV5 = false) for appSearch."""

    def __init__(
        self,
        device: dict[str, str] | None = None,
        *,
        process_nonce: str | None = None,
        process_started: int | None = None,
    ):
        self.device = dict(device or DEFAULT_DEVICE_VALUES)
        self.process_nonce = (
            process_nonce
            if process_nonce is not None
            else base64.urlsafe_b64encode(secrets.token_bytes(18)).decode("ascii").rstrip("=")
        )
        self.process_started = int(time.time() * 1000) if process_started is None else int(process_started)

    @staticmethod
    def encode_component(value: str) -> str:
        return quote(str(value), safe="-_.*")

    @classmethod
    def encode_params(cls, values: dict[str, str]) -> str:
        return "&".join(f"{cls.encode_component(k)}={cls.encode_component(v)}" for k, v in values.items())

    def _device_proto(self, identity: dict[str, str]) -> bytes:
        ps = self.process_started
        return _proto(
            (1, 1, "sint"),
            (2, 2, "sint"),
            (3, "8662", "string"),
            (4, identity["device_id"], "string"),
            (5, self.process_nonce, "string"),
            (6, "!noperm!", "string"),
            (7, -888888, "sint"),
            (8, -888888, "sint"),
            (9, 3, "sint"),
            (10, -888888, "sint"),
            (11, "!notset!", "string"),
            (12, "Asia/Shanghai,8", "string"),
            (13, "zh_CN", "string"),
            (14, 4, "sint"),
            (16, 0.0, "float"),
            (17, 0.0, "float"),
            (18, 0.0, "float"),
            (19, 0.0, "float"),
            (20, 0.0, "float"),
            (21, 0.0, "float"),
            (22, "16", "string"),
            (23, 41, "sint"),
            (24, 36, "sint"),
            (25, ps, "sint"),
            (26, ps, "sint"),
            (27, ps, "sint"),
            (28, ps, "sint"),
            (29, -1, "sint"),
            (30, "25053RT47C", "string"),
            (31, "Redmi", "string"),
            (32, "25053RT47C", "string"),
            (33, "25053RT47C", "string"),
            (34, "Xiaomi", "string"),
            (35, "Redmi", "string"),
            (36, "Redmi", "string"),
            (38, 31, "sint"),
        )

    def medusa_v3(
        self,
        url: str,
        body: bytes | None,
        ts: int,
        identity: dict[str, str],
        *,
        now_ms: int | None = None,
        rand_fn=None,
    ) -> str:
        rand32 = (lambda: secrets.randbits(32)) if rand_fn is None else rand_fn
        now_sec = int(time.time()) if now_ms is None else int(now_ms) // 1000
        body_md5 = hashlib.md5(body).digest() if body is not None else bytes(16)
        query_bytes = url.partition("?")[2].encode("utf-8")
        query_sm3 = sm3(query_bytes)
        query_body_ts = hash_f13_v3(query_sm3, body_md5, ts)
        nested = _proto(
            (1, 111, "sint"),
            (2, 10, "sint"),
            (3, 694367, "sint"),
            (5, 586952199, "sint"),
        )
        message_rand = _u32(rand32())
        env_launch = 100 + secrets.randbelow(21)
        env_pid = 10001 + secrets.randbelow(2000)
        version = identity["version_name"]
        env = _proto(
            (1, env_launch, "sint"),
            (2, 146331399, "sint"),
            (3, 146331396, "sint"),
            (5, 7, "sint"),
            (6, "v04.06.04.03-bugfix", "string"),
            (7, env_pid, "sint"),
            (12, self._device_proto(identity), "bytes"),
            (13, _proto((1, now_sec, "sint"), (2, -2, "sint"), (4, 200, "sint")), "bytes"),
            (14, version, "string"),
        )
        query_hash = sm3(query_bytes + body_md5 + b"none")
        message = _proto(
            (1, bytes.fromhex("f7e85ffad7d7dc3bd62ac87057cf6118"), "bytes"),
            (2, 3, "sint"),
            (3, message_rand, "sint"),
            (4, "8662", "string"),
            (5, identity["device_id"], "string"),
            (6, "1588093228", "string"),
            (7, version, "string"),
            (8, "v04.06.04-ml-android", "string"),
            (9, 67503104, "sint"),
            (10, bytes.fromhex("4001000000000000"), "bytes"),
            (12, ts, "sint"),
            (13, query_body_ts, "bytes"),
            (14, query_sm3[:6], "bytes"),
            (15, nested, "bytes"),
            (16, self.process_nonce, "string"),
            (17, ts, "sint"),
            (19, query_hash, "bytes"),
            (20, "none", "string"),
            (21, 312, "sint"),
            (23, env, "bytes"),
            (
                24,
                '{"cmr":16777216,"cmr2":16777216,"un_h":1879194040,"vpn":0,"kd":0,"fkd":3672518972,"pd":-1872573247,"dyn":"","do":0,"tk":true}',
                "string",
            ),
        )
        r = rand32()
        digest = sm3(_SEARCH_SIGN_KEY + _le32(r) + _SEARCH_SIGN_KEY)
        d1 = (r >> 16) & 255
        seed = _le32(~((((d1 << 11) | (_u32(r) >> 24)) ^ (d1 >> 5) ^ d1)))
        transformed = bytearray((bytes.fromhex("4001000000000000") + _xmxor_v3(message, digest))[::-1])
        for i in range(len(transformed)):
            transformed[i] ^= seed[(~i) & 3]
        check = ((query_sm3[0] & 63) << 14) | 0x18000001 | ((query_body_ts[0] & 63) << 8)
        packed = (
            b"\x35"
            + _le32(rand32())
            + _le32(check)
            + bytes(transformed)
            + bytes(((r >> 16) & 255, (r >> 24) & 255))
        )
        encrypted = AesV3(_SEARCH_AES_KEY, ts).encrypt(packed, _SEARCH_AES_IV)
        prefix = bytearray()
        for i in range(0, 20, 4):
            prefix.extend(_le32(struct.unpack("<I", _SEARCH_VERSION_BYTES[i : i + 4])[0] ^ ts))
        return base64.b64encode(
            bytes(prefix) + bytes((r & 255, (r >> 8) & 255, 0, 1)) + encrypted
        ).decode("ascii")

    def sign(
        self,
        base: str,
        values: dict[str, str],
        body: bytes | None = None,
        identity: dict[str, str] | None = None,
        *,
        now_ms: int | None = None,
    ) -> tuple[str, dict[str, str]]:
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        ts = now // 1000
        who = identity or self.device
        body_md5 = hashlib.md5(body).digest() if body is not None else bytes(16)
        for offset in range(128):
            ticket = now + offset
            params = dict(values)
            params["ts"] = str(ts)
            params["_rticket"] = str(ticket)
            query = self.encode_params(params)
            if (_branch_iv(sm3(query.encode("utf-8")), body_md5, ts) & 15) % 3 != 0:
                continue
            url = f"{base}?{query}"
            headers = {
                "User-Agent": VIDEO_UA if body is not None else APP_UA,
                "Accept": "application/json; charset=utf-8,application/x-protobuf",
                "Accept-Language": "zh-CN,zh;q=0.9",
                "x-ss-req-ticket": str(ticket),
                "x-tt-request-tag": "t=0;n=0",
                "passport-sdk-version": "50561",
                "sdk-version": "2",
                "x-xs-from-web": "0",
                "x-khronos": str(ts),
                "x-ladon": base64.b64encode(_be32(ts)).decode("ascii"),
                "x-argus": base64.b64encode(_le32(ts)).decode("ascii"),
                "x-gorgon": gorgon_v3(query, body, ts, secrets.randbits(16)),
                "x-helios": ladon(ts, 1588093228, 8662, _le32(secrets.randbits(32))),
                "x-medusa": self.medusa_v3(url, body, ts, who, now_ms=now),
                "x-tt-dt": "",
            }
            if body is not None:
                headers["Content-Type"] = "application/json; charset=UTF-8"
                headers["x-vc-bdturing-sdk-version"] = "3.7.2.cn"
                headers["x-ss-stub"] = body_md5.hex().upper()
            return url, headers
        raise SearchUnavailableError("无法生成搜索请求签名")


_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SEASON_RE = re.compile(r"第[零〇一二三四五六七八九十百千万两0-9]+[季部集]")
_ID_RE = re.compile(r"^[0-9]{1,30}$")


def clean_title(value: str) -> str:
    text = _HTML_TAG_RE.sub("", str(value or ""))
    return _html.unescape(text).strip()


def clean_url(value: str) -> str:
    text = str(value or "").strip()
    if text.startswith("//"):
        return "https:" + text
    return text


def _normalized_text(value: str) -> str:
    norm = unicodedata.normalize("NFKC", str(value or "")).lower()
    return "".join(ch for ch in norm if ch.isalnum())


def _str_field(obj: dict[str, Any], key: str) -> str:
    v = obj.get(key)
    return str(v).strip() if v is not None else ""


def _int_field(obj: dict[str, Any], key: str, default: int = 0) -> int:
    v = obj.get(key)
    if v is None or v == "":
        return default
    try:
        return int(v)
    except (TypeError, ValueError):
        return default



def _format_heat_value(raw: Any) -> str:
    if raw is None or raw == "":
        return ""
    if isinstance(raw, dict):
        raw = raw.get("text") or raw.get("value")
    if raw is None or raw == "":
        return ""
    text = str(raw).strip()
    if not text:
        return ""
    if "热度" in text:
        return text
    try:
        num = int(text)
    except ValueError:
        return text
    if num < 0:
        return ""
    if num >= 10000:
        return f"{num / 10000:.2f}".rstrip("0").rstrip(".") + "万热度"
    return f"{num}热度"


def _extract_heat(*objs: dict[str, Any]) -> str:
    for obj in objs:
        if not isinstance(obj, dict):
            continue
        for key in ("secondary_info_list", "secondary_infos", "recommend_reason_list"):
            entries = obj.get(key)
            if isinstance(entries, list):
                for entry in entries:
                    if not isinstance(entry, dict):
                        continue
                    val = entry.get("content")
                    if isinstance(val, dict):
                        val = val.get("text")
                    if isinstance(val, str) and "热度" in val and val.strip():
                        return val.strip()
        captions = obj.get("series_sub_title_list")
        if isinstance(captions, list):
            for cap in captions:
                if isinstance(cap, str) and "热度" in cap and cap.strip():
                    return cap.strip()
        sub = _str_field(obj, "sub_title")
        if "热度" in sub:
            return sub
        for field in (
            "heat", "heat_value", "heat_score", "hot_value", "hot_score",
            "hotness", "popularity", "popularity_score", "heat_index", "hot_index",
        ):
            formatted = _format_heat_value(obj.get(field))
            if formatted:
                return formatted
    return ""


def prioritize_items(items: list[SeriesItem], keyword: str) -> list[SeriesItem]:
    """Port of SearchPayload.prioritize(): relevance filtering & ranking."""
    query = _normalized_text(keyword)
    if not query:
        return items
    # Server resolves pinyin/initials; Chinese titles cannot contain Latin queries.
    if any("a" <= ch <= "z" for ch in query) and all(("a" <= ch <= "z") or ch.isdigit() for ch in query):
        return items
    series_query = _SEASON_RE.sub("", query)
    filtered = []
    for item in items:
        title = _normalized_text(item.title)
        if title == query or query in title or (len(series_query) >= 2 and series_query in title):
            filtered.append(item)

    def rank(item: SeriesItem) -> int:
        title = _normalized_text(item.title)
        if title == query:
            return 0
        if title.startswith(query):
            return 1
        if query in title:
            return 2
        return 3

    return sorted(filtered, key=rank)


def parse_app_search_payload(body: str | dict[str, Any], tab_type: int, keyword: str) -> SearchPage:
    """Port of SearchPayload.parse()."""
    if isinstance(body, dict):
        data = body
    else:
        text = str(body or "").lstrip("\ufeff")
        if not text.strip():
            raise SearchUnavailableError("搜索服务返回空内容，请稍后重试")
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise SearchUnavailableError("搜索服务返回了无法识别的内容，请稍后重试") from exc
    if not isinstance(data, dict):
        raise SearchUnavailableError("搜索响应非 JSON 对象")
    code = data.get("code", data.get("Code", -1))
    if code != 0:
        raise SearchUnavailableError(f"搜索服务暂不可用（错误码 {code}），请稍后重试")
    tabs = data.get("search_tabs")
    if tabs is None and isinstance(data.get("data"), dict):
        tabs = data["data"].get("search_tabs")
    if not isinstance(tabs, list):
        raise SearchUnavailableError("搜索数据格式已变化，需要更新内容接口")
    tab = next((t for t in tabs if isinstance(t, dict) and _int_field(t, "tab_type", -1) == tab_type), None)
    if tab is None:
        label = "漫剧" if tab_type == 19 else "短剧"
        raise SearchUnavailableError(f"{label}搜索暂不可用，请稍后重试")
    rows = tab.get("data")
    if not isinstance(rows, list):
        raise SearchUnavailableError("搜索列表格式已变化，需要更新内容接口")

    tab_label = _str_field(tab, "title") or ("漫剧" if tab_type == 19 else "短剧")
    items: list[SeriesItem] = []
    seen_ids: set[str] = set()
    for cell in rows:
        if not isinstance(cell, dict):
            continue
        cells = [cell]
        raw_lynx = cell.get("lynx_data")
        embedded = None
        if isinstance(raw_lynx, dict):
            embedded = raw_lynx
        elif isinstance(raw_lynx, str) and raw_lynx.strip():
            try:
                embedded = json.loads(raw_lynx)
            except ValueError:
                embedded = None
        if isinstance(embedded, dict) and isinstance(embedded.get("cell_data"), list):
            cells.extend(x for x in embedded["cell_data"] if isinstance(x, dict))

        for row in cells:
            raw_videos = row.get("video_data")
            if isinstance(raw_videos, list):
                videos = [v for v in raw_videos if isinstance(v, dict)]
            elif isinstance(raw_videos, dict):
                videos = [raw_videos]
            else:
                videos = []
            for video in videos:
                sid = (
                    _str_field(video, "series_id")
                    or _str_field(row, "book_id")
                    or _str_field(row, "search_result_id")
                )
                hl = row.get("search_high_light") if isinstance(row.get("search_high_light"), dict) else {}
                hl_title = _str_field(hl.get("title"), "text") if isinstance(hl.get("title"), dict) else ""
                title = clean_title(
                    _str_field(video, "series_name")
                    or _str_field(video, "series_title")
                    or _str_field(video, "title")
                    or hl_title
                    or _str_field(row, "cell_name")
                )
                if not _ID_RE.match(sid) or not title or sid in seen_ids:
                    continue
                seen_ids.add(sid)
                count = _int_field(video, "episode_cnt")
                ep_label = f"全 {count} 集" if count > 0 else _str_field(video, "rec_text")
                cover = clean_url(
                    _str_field(video, "cover")
                    or _str_field(video, "cover_url")
                    or _str_field(video, "series_cover")
                )
                intro = _str_field(video, "video_desc") or _str_field(video, "series_intro")
                subtitle = _str_field(video, "sub_title")
                heat = _extract_heat(video, row)
                items.append(
                    SeriesItem(
                        id=sid,
                        title=title,
                        cover=cover,
                        intro=intro,
                        episode_label=ep_label,
                        subtitle=subtitle,
                        episodes=str(count) if count > 0 else "",
                        heat=heat,
                        tab=tab_label,
                    )
                )

    raw_more = tab.get("has_more")
    if isinstance(raw_more, bool):
        has_more = raw_more
    elif isinstance(raw_more, (int, float)):
        has_more = int(raw_more) != 0
    elif isinstance(raw_more, str):
        has_more = raw_more == "1" or raw_more.strip().lower() == "true"
    else:
        has_more = False

    next_offset_raw = _str_field(tab, "next_offset")
    next_offset = int(next_offset_raw) if next_offset_raw.isdigit() else None
    return SearchPage(
        items=prioritize_items(items, keyword),
        has_more=has_more,
        search_id=_str_field(tab, "search_id"),
        passback=_str_field(tab, "passback"),
        next_offset=next_offset,
    )


def _website_card(item: dict[str, Any]) -> SeriesItem:
    o = item.get("video_data") if isinstance(item.get("video_data"), dict) else item
    ep_info = o.get("series_episode_info") if isinstance(o.get("series_episode_info"), dict) else {}
    count = _int_field(o, "episode_cnt", _int_field(ep_info, "episode_cnt", 0))
    tags = o.get("tags") if isinstance(o.get("tags"), list) else o.get("category_list")
    if not isinstance(tags, list):
        tags = []
    tag_names = []
    for t in tags[:5]:
        if isinstance(t, dict):
            name = _str_field(t, "name")
        else:
            name = str(t or "").strip()
        if name:
            tag_names.append(name)
    ep_text = _str_field(o, "episode_right_text") or (f"全 {count} 集" if count > 0 else "")
    return SeriesItem(
        id=_str_field(o, "series_id"),
        title=clean_title(_str_field(o, "series_name") or _str_field(o, "series_title") or _str_field(item, "name")),
        cover=clean_url(_str_field(o, "series_cover")),
        intro=_str_field(o, "series_intro"),
        episode_label=ep_text,
        subtitle=" · ".join(tag_names),
        episodes=str(count) if count > 0 else "",
        heat=_extract_heat(o, item),
        tab="漫剧" if _str_field(o, "genre") == "205" else "短剧",
    )


def parse_website_search_payload(
    body: str | dict[str, Any], keyword: str, page: int, content_type: str | None = None
) -> SearchPage:
    """Port of ContentRepository.websiteSearch()."""
    if isinstance(body, dict):
        section = body
    else:
        try:
            section = json.loads(str(body or ""))
        except ValueError as exc:
            raise SearchUnavailableError("搜索响应格式已变化，请稍后重试") from exc
    if not isinstance(section, dict):
        raise SearchUnavailableError("搜索数据结构已变化")
    if "pageNum" in section and _int_field(section, "pageNum", -1) != page:
        raise SearchUnavailableError("搜索页码不匹配，请重新搜索")
    rows = section.get("searchList")
    if not isinstance(rows, list):
        raise SearchUnavailableError("搜索数据结构已变化")

    filtered = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        vd = row.get("video_data") if isinstance(row.get("video_data"), dict) else {}
        genre = _str_field(vd, "genre")
        if content_type is None:
            filtered.append(row)
        elif content_type == "comic" and genre == "205":
            filtered.append(row)
        elif content_type == "short" and (genre == "203" or not genre):
            filtered.append(row)

    cards = [_website_card(row) for row in filtered]
    valid: list[SeriesItem] = []
    seen: set[str] = set()
    for c in cards:
        if _ID_RE.match(c.id) and c.title and c.id not in seen:
            seen.add(c.id)
            valid.append(c)
    items = prioritize_items(valid, keyword)

    if "hasMore" in section:
        more = bool(section.get("hasMore"))
    elif _int_field(section, "totalPages", 0) > 0:
        more = page < _int_field(section, "totalPages", 0)
    else:
        more = page < 100
    return SearchPage(items=items, has_more=bool(rows) and page < 100 and more)


def parse_suggestions_payload(body: str | dict[str, Any]) -> list[str]:
    """Port of ContentRepository.searchSuggestions()."""
    data = body if isinstance(body, dict) else json.loads(str(body or "{}"))
    rows = data.get("suggest_list") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise SearchUnavailableError("搜索联想暂不可用")
    out: list[str] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = _str_field(row, "name")
        if not name:
            dw = row.get("display_words")
            if isinstance(dw, list) and dw:
                name = str(dw[0] or "").strip()
        if name and len(name) <= 80 and name not in seen:
            seen.add(name)
            out.append(name)
            if len(out) >= 8:
                break
    return out


@dataclass
class _SearchCursor:
    search_id: str
    passback: str
    offset: int | None
    updated_at: float
    has_more: bool
    device_id: str


class HongguoSearchClient:
    """Complete Python port of N3urda/hongguoTV search & suggestion client."""

    def __init__(
        self,
        pool=None,
        *,
        timeout: tuple[int, int] | int = (8, 25),
        mock_origin: str | None = None,
        clock=time.time,
    ):
        self.pool = pool
        self.timeout = timeout
        self.mock_origin = mock_origin
        self.clock = clock
        self._suggestion_web_id = str(uuid.uuid4())
        self._lock = threading.RLock()
        self._search_cursors: dict[tuple[int, str, int], _SearchCursor] = {}
        self._app_search_routes: list[tuple[str | None, str]] = []
        self._signer_cache: tuple[str, AppSearchSigner] | None = None

    def _url(self, url: str) -> str:
        if not self.mock_origin:
            return url
        from urllib.parse import urlsplit
        u = urlsplit(url)
        return self.mock_origin.rstrip("/") + u.path + ("?" + u.query if u.query else "")

    @staticmethod
    def _normalize_type(tab_type: str | int | None) -> str | None:
        if tab_type is None:
            return None
        s = str(tab_type).strip().lower()
        if s in ("all", "1", ""):
            return None
        if s in ("11", "short"):
            return "short"
        if s in ("19", "comic"):
            return "comic"
        raise SearchError(f"不支持的搜索类型：{tab_type}")

    def _get_identity_and_signer(self) -> tuple[dict[str, str], AppSearchSigner, str]:
        if self.pool is not None:
            dev = self.pool.get(app_id=SEARCH_APP.pool_app_id, purpose="search")
        else:
            dev = {
                "device_id": DEFAULT_DEVICE_VALUES["device_id"],
                "install_id": DEFAULT_DEVICE_VALUES["iid"],
                "ttreq": "",
                "store_region": "",
                "store_region_src": "",
            }
        values = dict(DEFAULT_DEVICE_VALUES)
        values["device_id"] = str(dev["device_id"])
        values["iid"] = str(dev["install_id"])
        values.update(SEARCH_APP.version_fields())
        cookie = guest_cookie_header(APP_SEARCH_URL, dev, enabled=SEARCH_APP.send_guest_cookie)
        with self._lock:
            if self._signer_cache is not None and self._signer_cache[0] == values["device_id"]:
                signer = self._signer_cache[1]
            else:
                signer = AppSearchSigner(values)
                self._signer_cache = (values["device_id"], signer)
        return values, signer, cookie

    def _remember_cursor(self, tab_num: int, keyword: str, page: int, cursor: _SearchCursor):
        with self._lock:
            key = (tab_num, keyword, page)
            self._search_cursors.pop(key, None)
            self._search_cursors[key] = cursor
            while len(self._search_cursors) > 100:
                oldest = next(iter(self._search_cursors))
                self._search_cursors.pop(oldest, None)

    def app_search(self, keyword: str, page: int = 1, content_type: str = "short") -> SearchPage:
        keyword = keyword.strip()
        if not keyword or len(keyword) > 80 or not (1 <= page <= 100):
            raise SearchError("搜索关键词或页码无效")
        tab_num = 19 if content_type == "comic" else 11
        values, signer, cookie = self._get_identity_and_signer()
        device_id = values["device_id"]

        with self._lock:
            now = self.clock()
            expired = [
                k
                for k, c in self._search_cursors.items()
                if not (0 <= now - c.updated_at <= 300.0)
                or c.device_id != device_id
                or (page == 1 and k[0] == tab_num and k[1] == keyword)
            ]
            for k in expired:
                self._search_cursors.pop(k, None)
            cursor = self._search_cursors.get((tab_num, keyword, page - 1))

        if page > 1 and cursor is None:
            raise SearchSessionExpiredError()
        if cursor is not None and not cursor.has_more:
            self._remember_cursor(
                tab_num,
                keyword,
                page,
                _SearchCursor(
                    cursor.search_id, cursor.passback, cursor.offset, self.clock(), False, device_id
                ),
            )
            return SearchPage(items=[], has_more=False)

        offset = cursor.offset if (cursor is not None and cursor.offset is not None) else (page - 1) * 20
        values.update(
            {
                "query": keyword,
                "count": "20",
                "offset": str(offset),
                "tab_type": str(tab_num),
                "bookshelf_search_plan": "4",
                "use_correct": "true",
                "user_is_login": "0",
            }
        )
        if cursor is not None:
            if cursor.search_id:
                values["search_id"] = cursor.search_id
            if cursor.passback:
                values["passback"] = cursor.passback

        url, headers = signer.sign(APP_SEARCH_URL, values, identity=values)
        if cookie:
            headers["Cookie"] = cookie

        resp = requests.get(self._url(url), headers=headers, timeout=self.timeout)
        if resp.status_code >= 400:
            raise ContentHttpError(resp.status_code, f"App 搜索返回 HTTP {resp.status_code}")
        page_res = parse_app_search_payload(resp.text, tab_num, keyword)
        if self.pool is not None:
            self.pool.mark_verified(device_id)
        self._remember_cursor(
            tab_num,
            keyword,
            page,
            _SearchCursor(
                page_res.search_id,
                page_res.passback,
                page_res.next_offset,
                self.clock(),
                page_res.has_more,
                device_id,
            ),
        )
        return SearchPage(
            items=page_res.items,
            has_more=page_res.has_more and page < 100,
            search_id=page_res.search_id,
            passback=page_res.passback,
            next_offset=page_res.next_offset,
        )

    def website_search(
        self, keyword: str, page: int = 1, content_type: str | None = None
    ) -> SearchPage:
        keyword = keyword.strip()
        if not keyword or len(keyword) > 80 or not (1 <= page <= 100):
            raise SearchError("搜索关键词或页码无效")
        url = f"{WEB_SEARCH_URL}?query={AppSearchSigner.encode_component(keyword)}&page={page}"
        headers = {
            "User-Agent": VIDEO_UA,
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": f"{SITE_ORIGIN}/",
        }
        delays = (0.7, 1.5)
        last_exc: Exception | None = None
        for attempt in range(len(delays) + 1):
            try:
                resp = requests.get(self._url(url), headers=headers, timeout=self.timeout)
                if resp.status_code >= 400:
                    raise ContentHttpError(resp.status_code, f"官网搜索返回 HTTP {resp.status_code}")
                return parse_website_search_payload(resp.text, keyword, page, content_type)
            except ContentHttpError as exc:
                if exc.status_code in (401, 403, 404, 429, 444):
                    raise
                last_exc = exc
            except (requests.RequestException, SearchUnavailableError) as exc:
                last_exc = exc
            if attempt < len(delays):
                time.sleep(delays[attempt])
        raise SearchUnavailableError(f"官网搜索失败：{last_exc}") from last_exc

    def app_search_all(
        self, keyword: str, page: int = 1, content_type: str | None = None
    ) -> SearchPage:
        types = [content_type] if content_type is not None else ["short", "comic"]
        results = [self.app_search(keyword, page, t) for t in types]
        merged: dict[str, SeriesItem] = {}
        for res in results:
            for item in res.items:
                if item.id not in merged:
                    merged[item.id] = item
        return SearchPage(
            items=prioritize_items(list(merged.values()), keyword),
            has_more=any(r.has_more for r in results),
        )

    def search_all(
        self, keyword: str, page: int = 1, content_type: str | None = None
    ) -> SearchPage:
        keyword = keyword.strip()
        if not keyword or len(keyword) > 80 or not (1 <= page <= 100):
            raise SearchError("搜索关键词或页码无效")
        route = (content_type, keyword)
        with self._lock:
            use_app = route in self._app_search_routes
        if use_app:
            return self.app_search_all(keyword, page, content_type)
        try:
            return self.website_search(keyword, page, content_type)
        except ContentHttpError as exc:
            if exc.status_code != 444:
                raise
            with self._lock:
                if route not in self._app_search_routes:
                    self._app_search_routes.append(route)
                    while len(self._app_search_routes) > 100:
                        self._app_search_routes.pop(0)
            if page > 1:
                raise SearchSessionExpiredError() from exc
            return self.app_search_all(keyword, page, content_type)

    def search(
        self,
        keyword: str,
        page: int = 1,
        tab_type: str | int | None = "all",
        *,
        source: str = "auto",
    ) -> SearchPage:
        """Unified search matching N3urda/hongguoTV ContentRepository.search/searchAll."""
        ctype = self._normalize_type(tab_type)
        if source == "app":
            return self.app_search_all(keyword, page, ctype)
        if source == "web":
            return self.website_search(keyword, page, ctype)
        if ctype == "comic":
            return self.app_search(keyword, page, "comic")
        if ctype == "short":
            try:
                res = self.app_search(keyword, page, "short")
                if res.items or not res.has_more:
                    return res
            except SearchSessionExpiredError:
                raise
            except ContentHttpError as exc:
                if exc.status_code in (401,403,429):
                    raise
            except (SearchError, requests.RequestException):
                pass
            return self.search_all(keyword, page, "short")
        return self.search_all(keyword, page, None)

    def search_suggestions(self, keyword: str) -> list[str]:
        clean = keyword.strip()
        if not clean:
            return []
        if len(clean) > 80:
            raise SearchError("搜索关键词过长（最多 80 字）")
        url = (
            f"{SUGGESTION_URL}?app_id=8662&web_id={self._suggestion_web_id}"
            f"&query={AppSearchSigner.encode_component(clean)}&count=8"
        )
        headers = {
            "User-Agent": "Mozilla/5.0",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": f"{SITE_ORIGIN}/",
        }
        resp = requests.get(self._url(url), headers=headers, timeout=self.timeout)
        if resp.status_code >= 400:
            raise ContentHttpError(resp.status_code, f"联想词请求失败：HTTP {resp.status_code}")
        return parse_suggestions_payload(resp.text)