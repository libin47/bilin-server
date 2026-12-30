from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request
from pathlib import Path

from flask import current_app

from app.services.settings import get_setting
from app.utils.errors import ApiError

DEFAULT_ADCODE = "100000"
COUNTRY_NAME = "中国"
_boundary_cache: dict[str, dict] = {}

PROVIDERS = ("amap", "tencent", "baidu")


def normalize_adcode(value) -> str:
    text = str(value or "").strip()
    if not text:
        return DEFAULT_ADCODE
    if not text.isdigit():
        raise ApiError(422, "行政区划编码不正确")
    return text


def feature_level(adcode: str) -> str:
    code = normalize_adcode(adcode)
    if code == DEFAULT_ADCODE:
        return "country"
    if code.endswith("0000"):
        return "province"
    if code.endswith("00"):
        return "city"
    return "district"


def normalize_name(name: str | None) -> str:
    text = (name or "").strip().replace(" ", "")
    for suffix in (
        "特别行政区",
        "自治区",
        "自治州",
        "自治县",
        "自治旗",
        "地区",
        "省",
        "市",
        "区",
        "县",
        "旗",
        "盟",
    ):
        if text.endswith(suffix) and len(text) > len(suffix):
            text = text[: -len(suffix)]
            break
    return text


def geo_dir() -> Path:
    path = Path(current_app.config["GEO_DATA_DIR"])
    path.mkdir(parents=True, exist_ok=True)
    return path


def boundary_path(adcode: str) -> Path:
    return geo_dir() / f"{normalize_adcode(adcode)}_full.json"


def load_boundary(adcode) -> dict:
    code = normalize_adcode(adcode)
    cached = _boundary_cache.get(code)
    if cached is not None:
        return cached
    path = boundary_path(code)
    if not path.exists():
        _download_boundary(code, path)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ApiError(503, "行政区划数据读取失败") from exc
    if not payload.get("features"):
        raise ApiError(503, "行政区划数据不完整")
    _boundary_cache[code] = payload
    return payload


def _download_boundary(adcode: str, path: Path) -> None:
    source = str(current_app.config.get("GEO_SOURCE_URL") or "").rstrip("/")
    if not source:
        raise ApiError(503, "未配置行政区划数据源")
    url = f"{source}/{adcode}_full.json"
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            raw = response.read()
        payload = json.loads(raw)
    except Exception as exc:  # noqa: BLE001 - 网络异常统一降级
        raise ApiError(503, "行政区划边界下载失败，请检查服务器网络") from exc
    if not payload.get("features"):
        raise ApiError(503, "行政区划边界数据为空")
    try:
        path.write_bytes(raw)
    except OSError as exc:
        raise ApiError(503, "行政区划数据无法缓存") from exc


def boundary_name(adcode: str) -> str | None:
    code = normalize_adcode(adcode)
    if code == DEFAULT_ADCODE:
        return COUNTRY_NAME
    level = feature_level(code)
    if level == "province":
        parent = DEFAULT_ADCODE
    elif level == "city":
        parent = code[:2] + "0000"
    else:
        parent = code[:4] + "00"
    try:
        payload = load_boundary(parent)
    except ApiError:
        return None
    for feature in payload.get("features") or []:
        props = feature.get("properties") or {}
        if str(props.get("adcode")) == code:
            return props.get("name")
    return None


def breadcrumb_for(adcode: str) -> list[dict]:
    code = normalize_adcode(adcode)
    chain = [DEFAULT_ADCODE]
    if code != DEFAULT_ADCODE:
        if code.endswith("0000"):
            chain.append(code)
        elif code.endswith("00"):
            chain.extend([code[:2] + "0000", code])
        else:
            chain.extend([code[:2] + "0000", code[:4] + "00", code])
    items = []
    for item in chain:
        name = COUNTRY_NAME if item == DEFAULT_ADCODE else boundary_name(item)
        items.append({"adcode": item, "name": name or item})
    return items


def feature_center(feature: dict) -> tuple[float | None, float | None]:
    props = feature.get("properties") or {}
    for key in ("center", "centroid"):
        point = props.get(key)
        if isinstance(point, (list, tuple)) and len(point) == 2:
            try:
                return float(point[1]), float(point[0])
            except (TypeError, ValueError):
                continue
    lngs: list[float] = []
    lats: list[float] = []

    def walk(node) -> None:
        if not isinstance(node, (list, tuple)):
            return
        if len(node) >= 2 and all(isinstance(item, (int, float)) for item in node[:2]):
            lngs.append(float(node[0]))
            lats.append(float(node[1]))
            return
        for child in node:
            walk(child)

    walk((feature.get("geometry") or {}).get("coordinates"))
    if not lngs or not lats:
        return None, None
    return sum(lats) / len(lats), sum(lngs) / len(lngs)


def _ancestor_names(adcode: str) -> tuple[str | None, str | None]:
    """返回 (city, district) 名称；city 对市级为空，district 仅县级有值。"""
    code = normalize_adcode(adcode)
    level = feature_level(code)
    city = None
    if level == "city":
        city = boundary_name(code)
    elif level == "district":
        city = boundary_name(code[:4] + "00")
    return city, None


def place_from_feature(feature: dict) -> dict | None:
    props = feature.get("properties") or {}
    adcode = str(props.get("adcode") or "")
    if not adcode or not adcode.isdigit():
        return None
    lat, lng = feature_center(feature)
    level = feature_level(adcode)
    name = props.get("name") or adcode
    city, _ = _ancestor_names(adcode)
    province = boundary_name(adcode[:2] + "0000") if level != "province" else name
    district = name if level == "district" else None
    return {
        "name": name,
        "adcode": adcode,
        "level": level,
        "province": province,
        "city": name if level == "city" else city,
        "district": district,
        "lat": lat,
        "lng": lng,
        "source": "local",
    }


def _iter_cached_features():
    try:
        load_boundary(DEFAULT_ADCODE)
    except ApiError:
        pass
    seen: set[str] = set()
    for path in sorted(geo_dir().glob("*_full.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for feature in payload.get("features") or []:
            adcode = str((feature.get("properties") or {}).get("adcode") or "")
            if not adcode or not adcode.isdigit() or adcode in seen:
                continue
            seen.add(adcode)
            yield feature


def map_provider() -> tuple[str, str]:
    provider = (
        str(get_setting("map.provider") or current_app.config.get("MAP_PROVIDER") or "amap")
        .strip()
        .lower()
    )
    if provider not in PROVIDERS:
        provider = "amap"
    key = str(
        get_setting("map.key") or current_app.config.get("MAP_KEY") or ""
    ).strip()
    return provider, key


def _http_json(url: str) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=8) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - 外部服务异常统一降级
        raise ApiError(502, "地图服务请求失败") from exc


def _location(raw) -> tuple[float | None, float | None]:
    text = str(raw or "")
    if "," not in text:
        return None, None
    lng, lat = text.split(",", 1)
    try:
        return float(lat), float(lng)
    except ValueError:
        return None, None


def _place(
    *,
    name: str | None,
    adcode: str | None,
    province: str | None = None,
    city: str | None = None,
    district: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
    source: str,
) -> dict:
    code = str(adcode or "").strip()
    return {
        "name": name or city or district or province or "",
        "adcode": code or None,
        "level": feature_level(code) if code else None,
        "province": province,
        "city": city,
        "district": district,
        "lat": lat,
        "lng": lng,
        "source": source,
    }


def _amap_search(keyword: str, key: str) -> list[dict]:
    url = (
        "https://restapi.amap.com/v3/geocode/geo?output=JSON&key="
        + urllib.parse.quote(key)
        + "&address="
        + urllib.parse.quote(keyword)
    )
    payload = _http_json(url)
    if str(payload.get("status")) != "1":
        raise ApiError(502, payload.get("info") or "高德地理编码失败")
    items = []
    for row in payload.get("geocodes") or []:
        city = row.get("city")
        if isinstance(city, list):
            city = city[0] if city else None
        lat, lng = _location(row.get("location"))
        items.append(
            _place(
                name=row.get("formatted_address") or row.get("district"),
                adcode=row.get("adcode"),
                province=row.get("province"),
                city=city,
                district=row.get("district"),
                lat=lat,
                lng=lng,
                source="amap",
            )
        )
    return items


def _amap_reverse(lat: float, lng: float, key: str) -> dict:
    url = (
        "https://restapi.amap.com/v3/geocode/regeo?output=JSON&key="
        + urllib.parse.quote(key)
        + "&location="
        + urllib.parse.quote(f"{lng},{lat}")
    )
    payload = _http_json(url)
    if str(payload.get("status")) != "1":
        raise ApiError(502, payload.get("info") or "高德逆地理编码失败")
    component = (payload.get("regeocode") or {}).get("addressComponent") or {}
    city = component.get("city")
    if isinstance(city, list):
        city = city[0] if city else None
    return _place(
        name=(payload.get("regeocode") or {}).get("formatted_address"),
        adcode=component.get("adcode"),
        province=component.get("province"),
        city=city,
        district=component.get("district"),
        lat=lat,
        lng=lng,
        source="amap",
    )


def _tencent_search(keyword: str, key: str) -> list[dict]:
    url = (
        "https://apis.map.qq.com/ws/geocoder/v1/?key="
        + urllib.parse.quote(key)
        + "&address="
        + urllib.parse.quote(keyword)
    )
    payload = _http_json(url)
    if payload.get("status") != 0:
        raise ApiError(502, payload.get("message") or "腾讯地理编码失败")
    result = payload.get("result") or {}
    components = result.get("address_components") or {}
    location = result.get("location") or {}
    ad_info = result.get("ad_info") or {}
    return [
        _place(
            name=result.get("title") or result.get("address"),
            adcode=ad_info.get("adcode"),
            province=components.get("province"),
            city=components.get("city"),
            district=components.get("district"),
            lat=location.get("lat"),
            lng=location.get("lng"),
            source="tencent",
        )
    ]


def _tencent_reverse(lat: float, lng: float, key: str) -> dict:
    url = (
        "https://apis.map.qq.com/ws/geocoder/v1/?key="
        + urllib.parse.quote(key)
        + "&location="
        + urllib.parse.quote(f"{lat},{lng}")
    )
    payload = _http_json(url)
    if payload.get("status") != 0:
        raise ApiError(502, payload.get("message") or "腾讯逆地理编码失败")
    result = payload.get("result") or {}
    components = result.get("address_components") or {}
    ad_info = result.get("ad_info") or {}
    return _place(
        name=result.get("address"),
        adcode=ad_info.get("adcode"),
        province=components.get("province"),
        city=components.get("city"),
        district=components.get("district"),
        lat=lat,
        lng=lng,
        source="tencent",
    )


def _baidu_reverse(lat: float, lng: float, key: str) -> dict:
    url = (
        "https://api.map.baidu.com/reverse_geocoding/v3/?output=json&ak="
        + urllib.parse.quote(key)
        + "&location="
        + urllib.parse.quote(f"{lat},{lng}")
    )
    payload = _http_json(url)
    if payload.get("status") != 0:
        raise ApiError(502, payload.get("message") or "百度逆地理编码失败")
    result = payload.get("result") or {}
    component = result.get("addressComponent") or {}
    return _place(
        name=component.get("street") or result.get("formatted_address"),
        adcode=component.get("adcode"),
        province=component.get("province"),
        city=component.get("city"),
        district=component.get("district"),
        lat=lat,
        lng=lng,
        source="baidu",
    )


def _baidu_search(keyword: str, key: str) -> list[dict]:
    url = (
        "https://api.map.baidu.com/geocoding/v3/?output=json&ak="
        + urllib.parse.quote(key)
        + "&address="
        + urllib.parse.quote(keyword)
    )
    payload = _http_json(url)
    if payload.get("status") != 0:
        raise ApiError(502, payload.get("message") or "百度地理编码失败")
    location = (payload.get("result") or {}).get("location") or {}
    lat = location.get("lat")
    lng = location.get("lng")
    if lat is None or lng is None:
        return []
    place = _baidu_reverse(float(lat), float(lng), key)
    place["name"] = payload.get("result", {}).get("confidence")
    return [place]


def search_places(keyword: str) -> list[dict]:
    text = (keyword or "").strip()
    if not text:
        raise ApiError(422, "请输入要搜索的地名")
    provider, key = map_provider()
    if key:
        if provider == "tencent":
            return _tencent_search(text, key)
        if provider == "baidu":
            return _baidu_search(text, key)
        return _amap_search(text, key)

    needle = normalize_name(text).lower()
    matches = []
    for feature in _iter_cached_features():
        props = feature.get("properties") or {}
        name = props.get("name") or ""
        haystack = normalize_name(name).lower()
        if not haystack:
            continue
        if needle not in haystack and haystack not in needle:
            continue
        place = place_from_feature(feature)
        if place is not None:
            matches.append(place)
    matches.sort(key=lambda item: (len(item["name"]), item["adcode"]))
    return matches[:20]


def test_map_connectivity(keyword: str = "北京") -> dict:
    """使用已保存的提供商与 Key 发起一次受控地点搜索，验证连通性。"""
    text = (keyword or "").strip() or "北京"
    if len(text) > 60:
        raise ApiError(422, "测试关键词不能超过 60 个字符")
    provider, key = map_provider()
    if not key:
        raise ApiError(422, "请先配置并保存地图 API Key")
    items = search_places(text)
    return {
        "ok": True,
        "provider": provider,
        "keyword": text,
        "count": len(items),
        "sample": items[0] if items else None,
    }


def haversine(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    value = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(value))


def reverse_place(lat: float, lng: float) -> dict:
    provider, key = map_provider()
    if key:
        if provider == "tencent":
            return _tencent_reverse(lat, lng, key)
        if provider == "baidu":
            return _baidu_reverse(lat, lng, key)
        return _amap_reverse(lat, lng, key)

    best = None
    best_distance = None
    for feature in _iter_cached_features():
        center_lat, center_lng = feature_center(feature)
        if center_lat is None or center_lng is None:
            continue
        distance = haversine(lat, lng, center_lat, center_lng)
        if best_distance is None or distance < best_distance:
            best = feature
            best_distance = distance
    if best is None:
        raise ApiError(503, "尚无行政区划数据可反查，请先在设定中配置地图 Key")
    place = place_from_feature(best)
    if place is None:
        raise ApiError(503, "行政区划反查失败")
    place["source"] = "local"
    place["distance_km"] = round(best_distance or 0, 1)
    place["lat"] = lat
    place["lng"] = lng
    return place
