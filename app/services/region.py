from __future__ import annotations

import ipaddress
import json
import time
import urllib.parse
import urllib.request

from flask import current_app

from app.services.geo import map_provider

_CACHE: dict[str, tuple[float, str | None]] = {}


def clear_region_cache() -> None:
    _CACHE.clear()


def _lookup_enabled() -> bool:
    return bool(current_app.config.get("REGION_LOOKUP_ENABLED", True))


def _timeout() -> float:
    try:
        value = float(current_app.config.get("REGION_LOOKUP_TIMEOUT", 1.0))
    except (TypeError, ValueError):
        return 1.0
    return max(0.1, min(value, 2.0))


def _cache_ttl() -> int:
    try:
        return max(0, int(current_app.config.get("REGION_CACHE_TTL", 86400)))
    except (TypeError, ValueError):
        return 86400


def _normalize_ip(raw: str | None) -> tuple[ipaddress._BaseAddress | None, str | None]:
    text = (raw or "").strip()
    if not text:
        return None, None
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return None, None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return address, str(address)


def _is_local(address: ipaddress._BaseAddress) -> bool:
    return any(
        (
            address.is_private,
            address.is_loopback,
            address.is_link_local,
            address.is_reserved,
            address.is_unspecified,
            address.is_multicast,
        )
    )


def _combine(province, city) -> str | None:
    def _text(value) -> str:
        if isinstance(value, str):
            return value.strip()
        return ""

    province_text = _text(province)
    city_text = _text(city)
    if province_text and city_text and city_text != province_text:
        region = f"{province_text}{city_text}"
    else:
        region = province_text or city_text
    return region[:64] if region else None


def _query_amap(ip: str, key: str, timeout: float) -> str | None:
    query = urllib.parse.urlencode({"key": key, "ip": ip})
    url = f"https://restapi.amap.com/v3/ip?{query}"
    with urllib.request.urlopen(url, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if str(payload.get("status")) != "1":
        return None
    return _combine(payload.get("province"), payload.get("city"))


def _query_tencent(ip: str, key: str, timeout: float) -> str | None:
    query = urllib.parse.urlencode({"ip": ip, "key": key})
    url = f"https://apis.map.qq.com/ws/location/v1/ip?{query}"
    with urllib.request.urlopen(url, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("status") != 0:
        return None
    info = (payload.get("result") or {}).get("ad_info") or {}
    return _combine(info.get("province"), info.get("city"))


def _query_baidu(ip: str, key: str, timeout: float) -> str | None:
    query = urllib.parse.urlencode({"ak": key, "ip": ip, "coor": "bd09ll"})
    url = f"https://api.map.baidu.com/location/ip?{query}"
    with urllib.request.urlopen(url, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if str(payload.get("status")) != "0":
        return None
    detail = (payload.get("content") or {}).get("address_detail") or {}
    return _combine(detail.get("province"), detail.get("city"))


_QUERIES = {
    "amap": _query_amap,
    "tencent": _query_tencent,
    "baidu": _query_baidu,
}


def _lookup_public(ip: str) -> str | None:
    provider, key = map_provider()
    if not key:
        return None
    query = _QUERIES.get(provider)
    if query is None:
        return None
    try:
        return query(ip, key, _timeout())
    except Exception:  # noqa: BLE001 - 外部归属地查询失败静默降级
        return None


def resolve_region(raw_ip: str | None) -> str | None:
    """解析 IP 归属地：私网/回环返回「本地」，公网查询失败或未配置时返回 None。"""
    address, ip = _normalize_ip(raw_ip)
    if address is None or ip is None:
        return None
    if _is_local(address):
        return "本地"
    if not _lookup_enabled():
        return None

    now = time.monotonic()
    cached = _CACHE.get(ip)
    if cached is not None and cached[0] > now:
        return cached[1]

    region = _lookup_public(ip)
    if region:
        _CACHE[ip] = (now + _cache_ttl(), region)
        if len(_CACHE) > 512:
            expired = [key for key, (expire_at, _) in _CACHE.items() if expire_at <= now]
            for key in expired:
                _CACHE.pop(key, None)
    return region
