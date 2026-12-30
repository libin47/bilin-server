from __future__ import annotations

import hashlib
import ipaddress
import threading
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone

from flask import current_app

from app.extensions import db
from app.models.visit import VisitDaily, VisitPageDaily
from app.utils.errors import ApiError

LOCAL_TZ = timezone(timedelta(hours=8))
ONLINE_WINDOW = 300
DETAIL_TTL = 7 * 24 * 3600
DETAIL_RETENTION_DAYS = 7
MAX_PATH_LENGTH = 255

_LOCK = threading.Lock()
_MEMORY: dict[str, dict] = {}
_MEMORY_ONLINE: dict[str, float] = {}
_MEMORY_PEAK: dict[str, int] = {}
_CLIENTS: dict[str, object] = {}


def local_now() -> datetime:
    return datetime.now(LOCAL_TZ)


def _localize(value: datetime | None) -> datetime:
    current = value or local_now()
    if current.tzinfo is None:
        current = current.replace(tzinfo=LOCAL_TZ)
    return current.astimezone(LOCAL_TZ)


def local_date_str(value: datetime | None = None) -> str:
    return _localize(value).strftime("%Y-%m-%d")


def _redis_client():
    url = (current_app.config.get("REDIS_URL") or "").strip()
    if not url:
        return None
    cached = _CLIENTS.get(url)
    if cached is not None:
        return cached
    try:
        import redis

        client = redis.Redis.from_url(
            url, socket_connect_timeout=1, socket_timeout=2
        )
        client.ping()
        _CLIENTS[url] = client
        return client
    except Exception:  # noqa: BLE001  Redis 不可用时降级
        current_app.logger.warning("访问统计：Redis 不可用，改用进程内存储")
        return None


def _text(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "ignore")
    return "" if value is None else str(value)


def _memory_day(day: str) -> dict:
    data = _MEMORY.get(day)
    if data is None:
        data = {
            "visitors": {},
            "raw_ips": set(),
            "pages": {},
            "hourly_pv": [0] * 24,
            "hourly_ips": [set() for _ in range(24)],
            "region_pv": {},
            "region_ips": {},
            "pv": 0,
        }
        _MEMORY[day] = data
    return data


def _prune_memory(day: str) -> None:
    cutoff = (
        datetime.strptime(day, "%Y-%m-%d").date()
        - timedelta(days=DETAIL_RETENTION_DAYS + 1)
    ).strftime("%Y-%m-%d")
    for key in [item for item in _MEMORY if item < cutoff]:
        _MEMORY.pop(key, None)
    for key in [item for item in _MEMORY_PEAK if item < cutoff]:
        _MEMORY_PEAK.pop(key, None)


def reset_memory_store() -> None:
    with _LOCK:
        _MEMORY.clear()
        _MEMORY_ONLINE.clear()
        _MEMORY_PEAK.clear()


def normalize_path(raw: str) -> str:
    path = (raw or "").strip().split("#", 1)[0].split("?", 1)[0]
    if not path:
        path = "/"
    if not path.startswith("/"):
        path = "/" + path
    return path[:MAX_PATH_LENGTH]


def is_trackable_path(path: str) -> bool:
    if not path or not path.startswith("/"):
        return False
    lowered = path.lower()
    if lowered.startswith(("/api", "/admin", "/assets", "/static")):
        return False
    return True


def client_ip(request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    raw = forwarded.split(",")[0].strip() if forwarded else ""
    if not raw:
        raw = (request.headers.get("X-Real-IP") or "").strip()
    if not raw:
        raw = request.remote_addr or ""
    raw = raw.strip()
    if raw.startswith("::ffff:"):
        raw = raw[7:]
    return raw


def resolve_region(ip: str) -> str:
    if not ip:
        return "未知"
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return "未知"
    if address.is_private or address.is_loopback or address.is_reserved or address.is_link_local:
        return "本地"
    return "未知"


def parse_user_agent(ua: str) -> dict:
    raw = (ua or "").strip()
    low = raw.lower()
    if any(
        token in low
        for token in ("bot", "spider", "crawl", "slurp", "curl/", "python-requests")
    ):
        device = "Bot"
    elif "ipad" in low or "tablet" in low:
        device = "Tablet"
    elif "mobile" in low or "iphone" in low or "android" in low:
        device = "Mobile"
    else:
        device = "Desktop"

    if "edg/" in low or "edge/" in low:
        browser = "Edge"
    elif "opr/" in low or "opera" in low:
        browser = "Opera"
    elif "chrome/" in low or "crios/" in low:
        browser = "Chrome"
    elif "firefox/" in low or "fxios/" in low:
        browser = "Firefox"
    elif "safari/" in low:
        browser = "Safari"
    else:
        browser = "Other"

    if "windows" in low:
        os_name = "Windows"
    elif "iphone" in low or "ipad" in low or "ios" in low:
        os_name = "iOS"
    elif "android" in low:
        os_name = "Android"
    elif "mac os x" in low or "macintosh" in low:
        os_name = "macOS"
    elif "linux" in low:
        os_name = "Linux"
    else:
        os_name = "Other"
    return {"device": device, "browser": browser, "os": os_name}


def _visitor_hash(ip: str, ua: str) -> str:
    raw = f"{ip}|{ua}".encode("utf-8", "ignore")
    return hashlib.sha256(raw).hexdigest()[:32]


def _update_peak_redis(client, day: str, online: int) -> None:
    key = f"visit:peak:{day}"
    try:
        current = client.get(key)
        if current is None or online > int(current):
            client.set(key, online, ex=DETAIL_TTL)
    except Exception:  # noqa: BLE001
        pass


def _record_redis(client, day, hour, ts, path, ip, ua, visitor, region, meta):
    detail_key = f"visit:{day}:{visitor}"
    pipe = client.pipeline()
    pipe.hsetnx(detail_key, "first_at", ts)
    pipe.hset(
        detail_key,
        mapping={
            "ip": ip,
            "region": region,
            "ua": ua,
            "device": meta["device"],
            "browser": meta["browser"],
            "os": meta["os"],
            "last_at": ts,
            "last_path": path,
        },
    )
    pipe.hincrby(detail_key, "pv", 1)
    pipe.expire(detail_key, DETAIL_TTL)
    pipe.sadd(f"visit:ip:{day}", visitor)
    pipe.expire(f"visit:ip:{day}", DETAIL_TTL)
    pipe.sadd(f"visit:rawip:{day}", ip)
    pipe.expire(f"visit:rawip:{day}", DETAIL_TTL)
    pipe.incr(f"visit:pv:{day}")
    pipe.expire(f"visit:pv:{day}", DETAIL_TTL)
    pipe.zincrby(f"visit:pages:{day}", 1, path)
    pipe.expire(f"visit:pages:{day}", DETAIL_TTL)
    pipe.hincrby(f"visit:hourly_pv:{day}", str(hour), 1)
    pipe.expire(f"visit:hourly_pv:{day}", DETAIL_TTL)
    pipe.sadd(f"visit:hourly_ip:{day}:{hour}", visitor)
    pipe.expire(f"visit:hourly_ip:{day}:{hour}", DETAIL_TTL)
    pipe.hincrby(f"visit:region_pv:{day}", region, 1)
    pipe.expire(f"visit:region_pv:{day}", DETAIL_TTL)
    pipe.sadd(f"visit:region_ip:{day}:{region}", visitor)
    pipe.expire(f"visit:region_ip:{day}:{region}", DETAIL_TTL)
    pipe.zadd("visit:online", {visitor: ts})
    pipe.zremrangebyscore("visit:online", 0, ts - ONLINE_WINDOW)
    pipe.execute()
    online = int(client.zcard("visit:online"))
    _update_peak_redis(client, day, online)


def _record_memory(day, hour, ts, path, ip, ua, visitor, region, meta):
    with _LOCK:
        data = _memory_day(day)
        row = data["visitors"].get(visitor)
        if row is None:
            row = {
                "ip": ip,
                "region": region,
                "ua": ua,
                "device": meta["device"],
                "browser": meta["browser"],
                "os": meta["os"],
                "pv": 0,
                "first_at": ts,
                "last_at": ts,
                "last_path": path,
            }
            data["visitors"][visitor] = row
        row["pv"] += 1
        row["last_at"] = ts
        row["last_path"] = path
        data["raw_ips"].add(ip)
        data["pv"] += 1
        data["pages"][path] = data["pages"].get(path, 0) + 1
        data["hourly_pv"][hour] += 1
        data["hourly_ips"][hour].add(visitor)
        data["region_pv"][region] = data["region_pv"].get(region, 0) + 1
        data["region_ips"].setdefault(region, set()).add(visitor)
        _MEMORY_ONLINE[visitor] = ts
        cutoff = ts - ONLINE_WINDOW
        for key in [item for item, value in _MEMORY_ONLINE.items() if value < cutoff]:
            _MEMORY_ONLINE.pop(key, None)
        online = len(_MEMORY_ONLINE)
        if online > _MEMORY_PEAK.get(day, 0):
            _MEMORY_PEAK[day] = online
        _prune_memory(day)


def record_visit(
    path: str, ip: str, user_agent: str = "", now: datetime | None = None
) -> bool:
    normalized = normalize_path(path)
    if not is_trackable_path(normalized):
        return False
    current = _localize(now)
    day = current.strftime("%Y-%m-%d")
    hour = current.hour
    ts = int(current.timestamp())
    clean_ip = (ip or "").strip()[:64] or "unknown"
    ua = (user_agent or "")[:255]
    visitor = _visitor_hash(clean_ip, ua)
    region = resolve_region(clean_ip)
    meta = parse_user_agent(ua)

    client = _redis_client()
    if client is not None:
        try:
            _record_redis(
                client, day, hour, ts, normalized, clean_ip, ua, visitor, region, meta
            )
            return True
        except Exception:  # noqa: BLE001  写入失败时降级
            current_app.logger.warning("访问统计写入 Redis 失败，降级为进程内存储")
    _record_memory(day, hour, ts, normalized, clean_ip, ua, visitor, region, meta)
    return True


def _day_totals(day: str) -> dict:
    client = _redis_client()
    if client is not None:
        try:
            pv = int(client.get(f"visit:pv:{day}") or 0)
            uv = int(client.scard(f"visit:ip:{day}") or 0)
            ip_uv = int(client.scard(f"visit:rawip:{day}") or 0)
            if pv or uv or ip_uv:
                return {"pv": pv, "uv": uv, "ip_uv": ip_uv}
        except Exception:  # noqa: BLE001
            current_app.logger.warning("访问统计读取 Redis 失败，降级为进程内存储")
    with _LOCK:
        data = _MEMORY.get(day)
        if data is None:
            return {"pv": 0, "uv": 0, "ip_uv": 0}
        return {
            "pv": data["pv"],
            "uv": len(data["visitors"]),
            "ip_uv": len(data["raw_ips"]),
        }


def _online_now(ts: int) -> int:
    client = _redis_client()
    if client is not None:
        try:
            client.zremrangebyscore("visit:online", 0, ts - ONLINE_WINDOW)
            return int(client.zcard("visit:online") or 0)
        except Exception:  # noqa: BLE001
            pass
    with _LOCK:
        cutoff = ts - ONLINE_WINDOW
        for key in [item for item, value in _MEMORY_ONLINE.items() if value < cutoff]:
            _MEMORY_ONLINE.pop(key, None)
        return len(_MEMORY_ONLINE)


def _peak_online(day: str, online: int) -> int:
    stored = 0
    client = _redis_client()
    if client is not None:
        try:
            stored = int(client.get(f"visit:peak:{day}") or 0)
        except Exception:  # noqa: BLE001
            stored = 0
    if stored == 0:
        with _LOCK:
            stored = _MEMORY_PEAK.get(day, 0)
    return max(stored, online)


def visitor_summary(now: datetime | None = None) -> dict:
    current = _localize(now)
    day = current.strftime("%Y-%m-%d")
    ts = int(current.timestamp())
    totals = _day_totals(day)
    online = _online_now(ts)
    peak = _peak_online(day, online)
    return {
        "current_online": online,
        "today_pv": totals["pv"],
        "today_uv": totals["uv"],
        "today_ip_uv": totals["ip_uv"],
        "today_peak_online": peak,
    }


def _hourly_stats(day: str) -> list[dict]:
    points = [{"hour": hour, "pv": 0, "uv": 0} for hour in range(24)]
    client = _redis_client()
    if client is not None:
        try:
            mapping = client.hgetall(f"visit:hourly_pv:{day}") or {}
            for raw_hour, raw_value in mapping.items():
                hour = int(_text(raw_hour))
                if 0 <= hour < 24:
                    points[hour]["pv"] = int(raw_value)
            pipe = client.pipeline()
            for hour in range(24):
                pipe.scard(f"visit:hourly_ip:{day}:{hour}")
            counts = pipe.execute()
            for hour, value in enumerate(counts):
                points[hour]["uv"] = int(value or 0)
            if any(point["pv"] for point in points):
                return points
        except Exception:  # noqa: BLE001
            pass
    with _LOCK:
        data = _MEMORY.get(day)
        if data is not None:
            for hour in range(24):
                points[hour]["pv"] = data["hourly_pv"][hour]
                points[hour]["uv"] = len(data["hourly_ips"][hour])
    return points


def _page_stats(day: str, limit: int = 10) -> list[dict]:
    client = _redis_client()
    if client is not None:
        try:
            rows = client.zrevrange(f"visit:pages:{day}", 0, limit - 1, withscores=True)
            items = [
                {"path": _text(member), "pv": int(score)} for member, score in rows
            ]
            if items:
                return items
        except Exception:  # noqa: BLE001
            pass
    with _LOCK:
        data = _MEMORY.get(day)
        if data is None:
            return []
        items = [
            {"path": path, "pv": pv}
            for path, pv in sorted(
                data["pages"].items(), key=lambda item: (-item[1], item[0])
            )[:limit]
        ]
        return items


def _region_stats(day: str) -> list[dict]:
    client = _redis_client()
    if client is not None:
        try:
            mapping = client.hgetall(f"visit:region_pv:{day}") or {}
            if mapping:
                regions = [(_text(key), int(value)) for key, value in mapping.items()]
                pipe = client.pipeline()
                for region, _ in regions:
                    pipe.scard(f"visit:region_ip:{day}:{region}")
                counts = pipe.execute()
                items = [
                    {"region": region, "pv": pv, "uv": int(counts[index] or 0)}
                    for index, (region, pv) in enumerate(regions)
                ]
                items.sort(key=lambda item: (-item["pv"], item["region"]))
                return items
        except Exception:  # noqa: BLE001
            pass
    with _LOCK:
        data = _MEMORY.get(day)
        if data is None:
            return []
        items = [
            {
                "region": region,
                "pv": pv,
                "uv": len(data["region_ips"].get(region, set())),
            }
            for region, pv in data["region_pv"].items()
        ]
        items.sort(key=lambda item: (-item["pv"], item["region"]))
        return items


def _epoch_iso(value) -> str | None:
    try:
        ts = float(value)
    except (TypeError, ValueError):
        return None
    if ts <= 0:
        return None
    return datetime.fromtimestamp(ts, LOCAL_TZ).replace(microsecond=0).isoformat()


def _record_payload(day: str, visitor_hash: str, data: dict) -> dict:
    return {
        "date": day,
        "ip": data.get("ip") or "",
        "ip_hash": visitor_hash,
        "region": data.get("region") or "未知",
        "device": data.get("device") or "Other",
        "browser": data.get("browser") or "Other",
        "os": data.get("os") or "Other",
        "ua": data.get("ua") or "",
        "pv": int(data.get("pv") or 0),
        "last_path": data.get("last_path") or None,
        "first_at": _epoch_iso(data.get("first_at")),
        "last_at": _epoch_iso(data.get("last_at")),
    }


def _list_records(day: str) -> list[dict]:
    client = _redis_client()
    if client is not None:
        try:
            visitors = [ _text(item) for item in client.smembers(f"visit:ip:{day}") ]
            if visitors:
                pipe = client.pipeline()
                for visitor in visitors:
                    pipe.hgetall(f"visit:{day}:{visitor}")
                rows = []
                for visitor, raw in zip(visitors, pipe.execute()):
                    if not raw:
                        continue
                    data = {_text(key): _text(value) for key, value in raw.items()}
                    rows.append(_record_payload(day, visitor, data))
                rows.sort(key=lambda row: row["last_at"] or "", reverse=True)
                return rows
        except Exception:  # noqa: BLE001
            pass
    with _LOCK:
        data = _MEMORY.get(day)
        if data is None:
            return []
        rows = [
            _record_payload(day, visitor, row)
            for visitor, row in data["visitors"].items()
        ]
        rows.sort(key=lambda row: row["last_at"] or "", reverse=True)
        return rows


def _monthly_series(current: datetime) -> list[dict]:
    year, month = current.year, current.month
    days_in_month = monthrange(year, month)[1]
    today_key = current.strftime("%Y-%m-%d")
    today_date = current.date()
    start = date(year, month, 1)
    end = date(year, month, days_in_month)
    rows = VisitDaily.query.filter(
        VisitDaily.date >= start, VisitDaily.date <= end
    ).all()
    db_map = {
        row.date.strftime("%Y-%m-%d"): {
            "pv": row.pv,
            "uv": row.uv,
            "ip_uv": row.ip_uv,
        }
        for row in rows
    }
    points = []
    for day_number in range(1, days_in_month + 1):
        day_date = date(year, month, day_number)
        key = day_date.strftime("%Y-%m-%d")
        if key == today_key:
            live = _day_totals(key)
            if live["pv"] or live["uv"] or live["ip_uv"]:
                value = live
            else:
                value = db_map.get(key, {"pv": 0, "uv": 0, "ip_uv": 0})
        elif key in db_map:
            value = db_map[key]
        elif (
            day_date < today_date
            and (today_date - day_date).days <= DETAIL_RETENTION_DAYS
        ):
            value = _day_totals(key)
        else:
            value = {"pv": 0, "uv": 0, "ip_uv": 0}
        points.append(
            {
                "date": key,
                "pv": value["pv"],
                "uv": value["uv"],
                "ip_uv": value["ip_uv"],
            }
        )
    return points


def visit_stats(range_: str = "today", now: datetime | None = None) -> dict:
    current = _localize(now)
    day = current.strftime("%Y-%m-%d")
    ts = int(current.timestamp())
    totals = _day_totals(day)
    online = _online_now(ts)
    peak = _peak_online(day, online)
    return {
        "date": day,
        "range": range_,
        "overview": {
            "pv": totals["pv"],
            "uv": totals["uv"],
            "ip_uv": totals["ip_uv"],
            "online": online,
            "peak_online": peak,
        },
        "hourly": _hourly_stats(day),
        "monthly": _monthly_series(current),
        "pages": _page_stats(day, 10),
        "regions": _region_stats(day),
    }


def visit_records(
    date_str: str | None = None,
    ip: str | None = None,
    device: str | None = None,
    region: str | None = None,
    page: int = 1,
    page_size: int = 20,
    now: datetime | None = None,
) -> dict:
    current = _localize(now)
    today_date = current.date()
    if date_str:
        try:
            target = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ApiError(422, "日期格式应为 YYYY-MM-DD") from exc
    else:
        target = today_date
    if target > today_date or (today_date - target).days >= DETAIL_RETENTION_DAYS:
        raise ApiError(422, "仅可查询近 7 日访问明细")
    day = target.strftime("%Y-%m-%d")
    rows = _list_records(day)
    ip_filter = (ip or "").strip().lower()
    device_filter = (device or "").strip().lower()
    region_filter = (region or "").strip()
    filtered = []
    for row in rows:
        if ip_filter and ip_filter not in row["ip"].lower() and ip_filter not in row["ip_hash"]:
            continue
        if device_filter and row["device"].lower() != device_filter:
            continue
        if region_filter and row["region"] != region_filter:
            continue
        filtered.append(row)
    total = len(filtered)
    start = (page - 1) * page_size
    return {
        "date": day,
        "items": filtered[start : start + page_size],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


def flush_visits(target_date: str | None = None, now: datetime | None = None) -> dict:
    current = _localize(now)
    if target_date:
        try:
            target = datetime.strptime(target_date, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ApiError(422, "日期格式应为 YYYY-MM-DD") from exc
    else:
        target = current.date() - timedelta(days=1)
    day = target.strftime("%Y-%m-%d")
    totals = _day_totals(day)
    pages = _page_stats(day, limit=10000)
    if totals["pv"] == 0 and totals["uv"] == 0 and not pages:
        return {
            "date": day,
            "flushed": False,
            "pv": 0,
            "uv": 0,
            "ip_uv": 0,
            "pages": 0,
        }
    row = db.session.get(VisitDaily, target)
    if row is None:
        row = VisitDaily(date=target)
        db.session.add(row)
    row.pv = totals["pv"]
    row.uv = totals["uv"]
    row.ip_uv = totals["ip_uv"]
    VisitPageDaily.query.filter_by(date=target).delete(synchronize_session=False)
    for item in pages:
        db.session.add(VisitPageDaily(date=target, path=item["path"], pv=item["pv"]))
    db.session.commit()
    return {
        "date": day,
        "flushed": True,
        "pv": totals["pv"],
        "uv": totals["uv"],
        "ip_uv": totals["ip_uv"],
        "pages": len(pages),
    }
