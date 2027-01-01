from __future__ import annotations

from pathlib import Path

import click
from flask import current_app
from flask_migrate import upgrade

from app.config import PROJECT_DIR
from app.extensions import db
from app.models.album import Album, Volume
from app.models.setting import Setting
from app.models.user import User
from app.services.settings import DEFAULT_SETTINGS
from app.utils.auth import hash_password

SYSTEM_ALBUM_NAME = "系统相册"

DEFAULT_VOLUME_NAMES = (
    "主人头像卷",
    "游客头像卷",
    "首页配置卷",
    "博客图片卷",
    "博客分类封面卷",
    "相册封面卷",
    "游戏封面卷",
    "游戏卷",
    "行程封面卷",
    "友链卷",
    "图床其他卷",
    "登录背景卷",
    "页面卷",
    "系统资源卷",
    "收藏卷",
    "站点卷",
)


def register_cli(app) -> None:
    @app.cli.command("init-system")
    def init_system():
        """初始化数据库、系统相册与默认卷、主人账号、系统配置（幂等）。"""
        upgrade()

        album = Album.query.filter_by(is_system=True).first()
        if album is None:
            album = Album(name=SYSTEM_ALBUM_NAME, description="系统默认相册", is_system=True)
            db.session.add(album)
            db.session.flush()

        existing = {volume.name for volume in album.volumes}
        created_volumes = 0
        for name in DEFAULT_VOLUME_NAMES:
            if name in existing:
                continue
            db.session.add(Volume(album_id=album.id, name=name, is_system=True))
            created_volumes += 1

        owner = User.query.filter_by(role="owner").first()
        owner_created = False
        if owner is None:
            email = current_app.config["OWNER_EMAIL"].strip().lower()
            owner = User.query.filter_by(email=email).first()
            if owner is None:
                owner = User(
                    email=email,
                    role="owner",
                    username="owner",
                    nickname=current_app.config["OWNER_NICKNAME"],
                    password_hash=hash_password(current_app.config["OWNER_PASSWORD"]),
                    status="approved",
                )
                db.session.add(owner)
                owner_created = True
            else:
                owner.role = "owner"
                owner.status = "approved"
                click.echo("提示：同邮箱的游客账号已升级为主人账号")

        created_settings = 0
        for key, value in DEFAULT_SETTINGS.items():
            if db.session.get(Setting, key) is None:
                if key == "image.base_url":
                    value = current_app.config["IMAGE_BASE_URL"]
                db.session.add(Setting(key=key, value=value))
                created_settings += 1

        db.session.commit()

        click.echo(f"系统相册：{album.name}（id={album.id}）")
        click.echo(f"默认卷：共 {len(DEFAULT_VOLUME_NAMES)} 个，新增 {created_volumes} 个")
        click.echo(
            f"主人账号：{owner.email}（{'已创建' if owner_created else '已存在'}，"
            "密码取自 OWNER_PASSWORD 配置）"
        )
        click.echo(f"系统配置：新增 {created_settings} 项")

    @app.cli.command("restore-db")
    @click.argument("filename")
    @click.option("--yes", is_flag=True, help="确认覆盖当前数据库")
    def restore_db(filename, yes):
        """从备份目录恢复 SQLite 数据库（需 --yes 确认）。"""
        if not yes:
            raise click.UsageError("恢复会覆盖当前数据库，请追加 --yes 确认")
        from app.services.backup import restore_backup

        result = restore_backup(filename)
        click.echo(f"已从备份恢复数据库：{result['restored']}")

    @app.cli.command("repair-images")
    def repair_images():
        """按 EXIF 方向修正已入库图片宽高，并重新生成受影响的缩略图。"""
        from app.services.images import repair_image_orientation

        result = repair_image_orientation()
        click.echo(
            f"已检查 {result['checked']} 张图片，宽高修正 {len(result['fixed'])} 张，"
            f"缩略图重生成 {result['thumbnails_regenerated']} 张"
        )
        if result["missing_files"]:
            click.echo(f"缺失原图：{len(result['missing_files'])} 张")
        for item in result["fixed"]:
            click.echo(
                f"{item['hash'][:12]}… {item['from'][0]}×{item['from'][1]} -> "
                f"{item['to'][0]}×{item['to'][1]}"
            )

    @app.cli.command("legacy-migrate")
    @click.option(
        "--legacy-dir",
        default=str(PROJECT_DIR / "示例" / "旧站数据"),
        show_default=True,
        help="旧站 JSON 目录",
    )
    @click.option(
        "--legacy-img",
        default=str(PROJECT_DIR / "示例" / "旧站img"),
        show_default=True,
        help="旧站 zimg 本地图片目录",
    )
    @click.option(
        "--album-out",
        default=str(PROJECT_DIR / "示例" / "旧站图片"),
        show_default=True,
        help="相册图片导出目录",
    )
    @click.option("--dry-run", is_flag=True, help="仅校验与统计，不写数据库、不导出文件")
    @click.option("--only", default="", help="仅处理指定模块，逗号分隔，如 notes,pages,albums")
    @click.option("--report", default="", help="迁移报告 JSON 路径")
    @click.option("--manifest", default="", help="迁移清单 JSON 路径")
    def legacy_migrate(legacy_dir, legacy_img, album_out, dry_run, only, report, manifest):
        """迁移旧站 JSON、本地图床图片与相册导出。"""
        from app.services.legacy_migration import run_legacy_migration

        modules = tuple(item.strip() for item in (only or "").split(",") if item.strip())
        report_path = (
            Path(report)
            if report
            else Path(app.instance_path) / "legacy_migration_report.json"
        )
        manifest_path = (
            Path(manifest)
            if manifest
            else Path(app.instance_path) / "legacy_migration_manifest.json"
        )
        try:
            result = run_legacy_migration(
                legacy_dir=Path(legacy_dir),
                legacy_img_dir=Path(legacy_img),
                album_out=Path(album_out),
                report_path=report_path,
                manifest_path=manifest_path,
                dry_run=dry_run,
                only=modules or None,
            )
        except Exception as exc:  # noqa: BLE001
            raise click.ClickException(str(exc)) from exc

        counts = result.get("counts", {})
        images = result.get("images", {})
        albums = result.get("albums", {})
        mode = "预检" if dry_run else "迁移"
        click.echo(
            f"{mode}完成：分类新增 {counts.get('categories_created', 0)} / 已有 {counts.get('categories_existing', 0)}，"
            f"随笔 {counts.get('notes_imported', 0)} 篇，博客 {counts.get('posts_imported', 0)} 篇，"
            f"页面 {counts.get('pages_imported', 0)} 篇，评论 {counts.get('comments_imported', 0)} 条，"
            f"说说 {counts.get('shuoshuo_imported', 0)} 条"
        )
        click.echo(
            f"图片：本地索引 {images.get('local_indexed', 0)}，需用 {images.get('local_required', 0)}，"
            f"已找到 {images.get('local_found', 0)}，本地已传 {images.get('local_uploaded', 0)}，"
            f"外链已传 {len(images.get('external_uploaded', []))}，"
            f"外链失败 {len(images.get('external_failed', []))}"
        )
        click.echo(
            f"相册：{albums.get('albums', 0)} 个相册，{albums.get('volumes', 0)} 个卷，"
            f"计划 {albums.get('files_planned', 0)} 张，复制 {albums.get('files_copied', 0)} 张"
        )
        click.echo(f"报告：{report_path}")
        if result.get("errors"):
            click.echo(f"存在 {len(result['errors'])} 条提示/错误，请查看报告。")
