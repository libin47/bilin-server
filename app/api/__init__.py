def register_blueprints(api):
    from app.api.access import blp as access_blp
    from app.api.admin_albums import blp as admin_albums_blp
    from app.api.admin_auth import blp as admin_auth_blp
    from app.api.admin_collections import blp as admin_collections_blp
    from app.api.admin_comments import blp as admin_comments_blp
    from app.api.admin_content import blp as admin_content_blp
    from app.api.admin_friends import blp as admin_friends_blp
    from app.api.admin_games import blp as admin_games_blp
    from app.api.admin_home import blp as admin_home_blp
    from app.api.admin_images import blp as admin_images_blp
    from app.api.admin_pages import blp as admin_pages_blp
    from app.api.admin_settings import blp as admin_settings_blp
    from app.api.admin_shuoshuo import blp as admin_shuoshuo_blp
    from app.api.admin_sites import blp as admin_sites_blp
    from app.api.admin_stats import blp as admin_stats_blp
    from app.api.admin_system import blp as admin_system_blp
    from app.api.admin_trips import blp as admin_trips_blp
    from app.api.admin_users import blp as admin_users_blp
    from app.api.admin_volumes import blp as admin_volumes_blp
    from app.api.albums import blp as albums_blp
    from app.api.auth import blp as auth_blp
    from app.api.blog import blp as blog_blp
    from app.api.collections import blp as collections_blp
    from app.api.comments import blp as comments_blp
    from app.api.friends import blp as friends_blp
    from app.api.games import blp as games_blp
    from app.api.health import blp as health_blp
    from app.api.home import blp as home_blp
    from app.api.images import blp as images_blp
    from app.api.pages import blp as pages_blp
    from app.api.search import blp as search_blp
    from app.api.shuoshuo import blp as shuoshuo_blp
    from app.api.site import blp as site_blp
    from app.api.sites import blp as site_links_blp
    from app.api.timeline import blp as timeline_blp
    from app.api.trips import blp as trips_blp
    from app.api.visits import blp as visits_blp
    from app.api.volumes import blp as volumes_blp

    for blueprint in (
        health_blp,
        site_blp,
        home_blp,
        blog_blp,
        comments_blp,
        pages_blp,
        albums_blp,
        games_blp,
        trips_blp,
        friends_blp,
        auth_blp,
        access_blp,
        volumes_blp,
        images_blp,
        search_blp,
        visits_blp,
        shuoshuo_blp,
        collections_blp,
        site_links_blp,
        timeline_blp,
        admin_auth_blp,
        admin_comments_blp,
        admin_content_blp,
        admin_games_blp,
        admin_trips_blp,
        admin_friends_blp,
        admin_users_blp,
        admin_pages_blp,
        admin_settings_blp,
        admin_shuoshuo_blp,
        admin_collections_blp,
        admin_sites_blp,
        admin_albums_blp,
        admin_images_blp,
        admin_volumes_blp,
        admin_home_blp,
        admin_stats_blp,
        admin_system_blp,
    ):
        api.register_blueprint(blueprint)
