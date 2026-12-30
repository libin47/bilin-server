from __future__ import annotations

import click
from flask import current_app
from flask_migrate import upgrade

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
