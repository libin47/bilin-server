from __future__ import annotations

import io
import json
from pathlib import Path
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

from flask import current_app
from PIL import Image as PILImage
from PIL import ImageDraw, ImageFont

from app.extensions import db
from app.models.game import Game
from app.services.game import sync_game_images
from app.services.images import image_url, upload_bytes
from app.services.settings import steamgriddb_api_key
from app.utils.errors import ApiError

MAX_BYTES = 12 * 1024 * 1024
USER_AGENT = "bilin-game-art/1.0"
ALLOWED_ASSET_HOSTS = (
    "steamstatic.com",
    "steamgriddb.com",
    "steampowered.com",
    "akamaihd.net",
)

FONT_CANDIDATES = (
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
)

COVER_SIZE = (600, 900)
BANNER_SIZE = (1280, 360)


def _font(size: int):
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _gradient(size: tuple[int, int], title: str) -> bytes:
    width, height = size
    top = (22, 18, 48)
    bottom = (12, 120, 140)
    image = PILImage.new("RGB", size, top)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        ratio = y / max(height - 1, 1)
        draw.line(
            [(0, y), (width, y)],
            fill=tuple(int(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3)),
        )
    text = (title or "GAME").strip()[:32]
    font = _font(max(20, min(width, height) // 12))
    try:
        box = draw.textbbox((0, 0), text, font=font)
        draw.text(
            ((width - (box[2] - box[0])) / 2, (height - (box[3] - box[1])) / 2),
            text,
            fill=(240, 248, 255),
            font=font,
        )
    except (OSError, UnicodeError):
        pass
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=88)
    return buffer.getvalue()


def placeholder_assets(name: str, slots: set[str]) -> dict[str, bytes]:
    assets: dict[str, bytes] = {}
    if "cover" in slots:
        assets["cover"] = _gradient(COVER_SIZE, name)
    if "banner" in slots:
        assets["banner"] = _gradient(BANNER_SIZE, name)
    return assets


def _get_json(url: str, key: str, timeout: int) -> dict:
    request = Request(
        url,
        headers={"Authorization": f"Bearer {key}", "User-Agent": USER_AGENT},
    )
    with urlopen(request, timeout=timeout) as response:  # noqa: S310
        raw = response.read(4 * 1024 * 1024)
    return json.loads(raw.decode("utf-8"))


def _download(url: str, timeout: int) -> bytes | None:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310
        data = response.read(MAX_BYTES + 1)
    return data if len(data) <= MAX_BYTES else None


def _get_json_public(url: str, timeout: int) -> dict:
    """不带 SteamGridDB 凭据的公共请求（Steam 商店接口）。"""
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310
        raw = response.read(4 * 1024 * 1024)
    return json.loads(raw.decode("utf-8"))


def _steam_app_id(query: str, timeout: int) -> int | None:
    """关键词为纯数字时直接当 AppID；否则尝试 Steam 商店搜索。"""
    text = (query or "").strip()
    if text.isdigit():
        return int(text)
    if not text:
        return None
    payload = _get_json_public(
        "https://store.steampowered.com/api/storesearch/?term="
        + quote(text)
        + "&l=schinese&cc=CN",
        timeout,
    )
    items = payload.get("items") or []
    return items[0].get("id") if items else None


def steam_store_assets(query: str, slots: set[str]) -> dict[str, bytes]:
    """Steam 商店 appdetails：无需 Key，但需 AppID（关键词纯数字时直接使用）。"""
    timeout = current_app.config.get("GAME_COVER_TIMEOUT", 8)
    assets: dict[str, bytes] = {}
    try:
        app_id = _steam_app_id(query, timeout)
        if not app_id:
            return {}
        payload = _get_json_public(
            f"https://store.steampowered.com/api/appdetails?appids={app_id}"
            "&l=schinese&cc=CN",
            timeout,
        )
        node = payload.get(str(app_id)) or {}
        if not node.get("success"):
            return {}
        data = node.get("data") or {}
        cdn = f"https://cdn.akamai.steamstatic.com/steam/apps/{app_id}/"
        cover_urls = [cdn + "library_600x900.jpg", data.get("header_image")]
        banner_urls = [data.get("background_raw"), data.get("header_image")]
        for slot, urls in (("cover", cover_urls), ("banner", banner_urls)):
            if slot not in slots:
                continue
            for url in urls:
                if not url:
                    continue
                image = _download(url, timeout)
                if image:
                    assets[slot] = image
                    break
    except Exception:  # noqa: BLE001  网络/接口异常时交给下一来源
        current_app.logger.warning("Steam 商店图片抓取失败", exc_info=True)
    return assets


def steamgriddb_assets(name: str, slots: set[str]) -> dict[str, bytes]:
    key = steamgriddb_api_key()
    if not key:
        return {}
    timeout = current_app.config.get("GAME_COVER_TIMEOUT", 8)
    endpoints = {
        "cover": ["grids/game/{id}?dimensions=600x900,512x512"],
        "banner": [
            "heroes/game/{id}",
            "grids/game/{id}?dimensions=920x430,460x215",
        ],
    }
    assets: dict[str, bytes] = {}
    try:
        search = _get_json(
            "https://www.steamgriddb.com/api/v2/search/autocomplete/"
            + quote(name.strip()),
            key,
            timeout,
        )
        games = search.get("data") or []
        if not games:
            return {}
        game_id = games[0].get("id")
        for slot in slots:
            if game_id is None:
                continue
            for template in endpoints.get(slot, []):
                payload = _get_json(
                    "https://www.steamgriddb.com/api/v2/" + template.format(id=game_id),
                    key,
                    timeout,
                )
                items = payload.get("data") or []
                if not items:
                    continue
                data = _download(items[0]["url"], timeout)
                if data:
                    assets[slot] = data
                    break
    except Exception:  # noqa: BLE001  网络/接口异常时回退占位图
        current_app.logger.warning("SteamGridDB 封面抓取失败", exc_info=True)
    return assets


def _candidate(url: str | None, label: str) -> dict | None:
    text = (url or "").strip()
    if not text or not _allowed_asset_url(text):
        return None
    return {"url": text, "label": label}


def _allowed_asset_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    return any(host == item or host.endswith("." + item) for item in ALLOWED_ASSET_HOSTS)


def steam_store_candidates(query: str) -> dict[str, list[dict]]:
    """列举 Steam 商店可用的竖版封面与横幅候选（仅返回地址，不落库）。"""
    timeout = current_app.config.get("GAME_COVER_TIMEOUT", 8)
    result: dict[str, list[dict]] = {"cover": [], "banner": []}
    try:
        app_id = _steam_app_id(query, timeout)
        if not app_id:
            return result
        payload = _get_json_public(
            f"https://store.steampowered.com/api/appdetails?appids={app_id}"
            "&l=schinese&cc=CN",
            timeout,
        )
        node = payload.get(str(app_id)) or {}
        if not node.get("success"):
            return result
        data = node.get("data") or {}
        cdn = f"https://cdn.akamai.steamstatic.com/steam/apps/{app_id}/"
        cover_options = [
            (cdn + "library_600x900_2x.jpg", "Steam 封面 2x"),
            (cdn + "library_600x900.jpg", "Steam 封面 600×900"),
            (cdn + "capsule_616x353.jpg", "Steam 胶囊图"),
            (data.get("header_image"), "Steam 商店头图"),
        ]
        banner_options = [
            (data.get("background_raw"), "Steam 背景原图"),
            (cdn + "library_hero.jpg", "Steam 英雄横幅"),
            (data.get("header_image"), "Steam 商店头图"),
        ]
        seen: set[str] = set()
        for url, label in cover_options:
            item = _candidate(url, label)
            if item and item["url"] not in seen:
                seen.add(item["url"])
                result["cover"].append(item)
        for url, label in banner_options:
            item = _candidate(url, label)
            if item and item["url"] not in seen:
                seen.add(item["url"])
                result["banner"].append(item)
    except Exception:  # noqa: BLE001  网络/接口异常时返回已获取部分
        current_app.logger.warning("Steam 商店候选图获取失败", exc_info=True)
    return result


def steamgriddb_candidates(name: str) -> dict[str, list[dict]]:
    """列举 SteamGridDB 可用的封面与横幅候选（仅返回地址，不落库）。"""
    key = steamgriddb_api_key()
    result: dict[str, list[dict]] = {"cover": [], "banner": []}
    if not key or not (name or "").strip():
        return result
    timeout = current_app.config.get("GAME_COVER_TIMEOUT", 8)
    try:
        search = _get_json(
            "https://www.steamgriddb.com/api/v2/search/autocomplete/"
            + quote(name.strip()),
            key,
            timeout,
        )
        games = search.get("data") or []
        if not games:
            return result
        game_id = games[0].get("id")
        if game_id is None:
            return result
        grids = _get_json(
            f"https://www.steamgriddb.com/api/v2/grids/game/{game_id}"
            "?dimensions=600x900,512x512",
            key,
            timeout,
        ).get("data") or []
        for item in grids[:24]:
            candidate = _candidate(
                item.get("url"),
                f"封面 {item.get('width') or '?'}×{item.get('height') or '?'}",
            )
            if candidate:
                result["cover"].append(candidate)
        heroes = _get_json(
            f"https://www.steamgriddb.com/api/v2/heroes/game/{game_id}",
            key,
            timeout,
        ).get("data") or []
        for item in heroes[:24]:
            candidate = _candidate(
                item.get("url"),
                f"横幅 {item.get('width') or '?'}×{item.get('height') or '?'}",
            )
            if candidate:
                result["banner"].append(candidate)
        banner_grids = _get_json(
            f"https://www.steamgriddb.com/api/v2/grids/game/{game_id}"
            "?dimensions=920x430,460x215",
            key,
            timeout,
        ).get("data") or []
        for item in banner_grids[:12]:
            candidate = _candidate(
                item.get("url"),
                f"横幅网格 {item.get('width') or '?'}×{item.get('height') or '?'}",
            )
            if candidate:
                result["banner"].append(candidate)
    except Exception:  # noqa: BLE001  网络/接口异常时返回已获取部分
        current_app.logger.warning("SteamGridDB 候选图获取失败", exc_info=True)
    return result


def fetch_cover_candidates(query: str) -> dict:
    text = (query or "").strip()
    if not text:
        return {
            "steam": {"cover": [], "banner": []},
            "steamgriddb": {"cover": [], "banner": []},
        }
    return {
        "steam": steam_store_candidates(text),
        "steamgriddb": steamgriddb_candidates(text),
    }


def apply_selected_assets(
    game: Game, cover_url: str | None = None, banner_url: str | None = None
) -> dict:
    """仅下载并落库用户选中的候选封面/横幅。"""
    targets: dict[str, str] = {}
    if cover_url:
        targets["cover"] = cover_url.strip()
    if banner_url:
        targets["banner"] = banner_url.strip()
    if not targets:
        raise ApiError(422, "请至少选择一张封面或横幅图片")
    for url in targets.values():
        if not _allowed_asset_url(url):
            raise ApiError(422, "仅支持从 Steam 商店或 SteamGridDB 获取的图片地址")

    timeout = current_app.config.get("GAME_COVER_TIMEOUT", 8)
    updated: list[str] = []
    for slot in ("cover", "banner"):
        url = targets.get(slot)
        if not url:
            continue
        try:
            data = _download(url, timeout)
        except Exception as exc:  # noqa: BLE001
            raise ApiError(502, f"所选图片下载失败：{exc}") from exc
        if not data:
            raise ApiError(502, "所选图片下载失败或超过大小限制")
        try:
            image = upload_bytes(data)
        except ApiError as exc:
            raise ApiError(422, f"所选图片无法识别：{exc.message}") from exc
        if slot == "cover":
            game.cover_hash = image.hash
        else:
            game.banner_hash = image.hash
        updated.append(slot)
    if updated:
        sync_game_images(game)
        db.session.commit()
    return {
        "source": "selected",
        "updated": updated,
        "cover_url": image_url(game.cover_hash),
        "banner_url": image_url(game.banner_hash),
    }


def fetch_assets(query: str, slots: set[str]) -> tuple[dict[str, bytes], str]:
    """按来源优先级补齐缺失槽位：Steam 商店 → SteamGridDB → 占位图。"""
    provider = (current_app.config.get("GAME_COVER_PROVIDER") or "auto").lower()
    if provider == "none" or not slots:
        return {}, "none"
    if provider == "placeholder":
        return placeholder_assets(query, slots), "placeholder"

    order = ["steam", "steamgriddb"] if provider == "auto" else [provider]
    collected: dict[str, bytes] = {}
    sources: list[str] = []
    for name in order:
        missing = slots - set(collected)
        if not missing:
            break
        if name == "steam":
            assets = steam_store_assets(query, missing)
        elif name == "steamgriddb":
            assets = steamgriddb_assets(query, missing)
        else:
            assets = {}
        if assets:
            collected.update(assets)
            sources.append(name)
    if collected:
        return collected, "+".join(sources)
    return placeholder_assets(query, slots), "placeholder"


def fill_missing_art(game: Game, force: bool = False) -> dict:
    """补齐缺失的封面/横幅：下载后走图床并归档到游戏封面卷或指定卷。"""
    slots: set[str] = set()
    if force or not game.cover_hash:
        slots.add("cover")
    if force or not game.banner_hash:
        slots.add("banner")
    if not slots:
        return {"source": "none", "updated": [], "cover_url": image_url(game.cover_hash)}

    assets, source = fetch_assets((game.art_query or game.name or "").strip(), slots)
    updated: list[str] = []
    for slot in ("cover", "banner"):
        if slot not in assets:
            continue
        try:
            image = upload_bytes(assets[slot])
        except ApiError:
            current_app.logger.warning("游戏图片无法识别，已跳过：%s %s", game.id, slot)
            continue
        if slot == "cover":
            game.cover_hash = image.hash
        else:
            game.banner_hash = image.hash
        updated.append(slot)
    if updated:
        sync_game_images(game)
        db.session.commit()
    return {
        "source": source,
        "updated": updated,
        "cover_url": image_url(game.cover_hash),
        "banner_url": image_url(game.banner_hash),
    }


def run_fetch_covers(game: Game | None = None) -> dict:
    """补齐缺失封面/横幅的实际执行逻辑，并返回更新过的游戏 id。"""
    targets = [game] if game is not None else Game.query.all()
    updated: list[int] = []
    for target in targets:
        if target is None or (target.cover_hash and target.banner_hash):
            continue
        try:
            result = fill_missing_art(target)
        except Exception:  # noqa: BLE001  单个失败不阻塞其余游戏
            current_app.logger.exception("游戏封面抓取失败：%s", target.id)
            continue
        if result.get("updated"):
            updated.append(target.id)
    return {"updated": updated}


def queue_fetch_covers(game: Game | None = None) -> None:
    """异步补齐游戏封面；eager 模式下直接执行，避免测试环境重复建 app。"""
    if current_app.config.get("CELERY_TASK_ALWAYS_EAGER"):
        from app.services.jobs import run_tracked_job

        run_tracked_job(
            "games.fetch_covers",
            lambda: run_fetch_covers(game),
            params={
                "trigger": "auto",
                "game_id": game.id if game is not None else None,
            },
        )
        return
    from app.tasks.games import fetch_game_covers_task

    fetch_game_covers_task.delay()
