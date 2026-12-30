from __future__ import annotations

from flask import Response

from app.services.seo import build_robots, build_sitemap


def register_seo_routes(app) -> None:
    @app.get("/sitemap.xml")
    def sitemap_xml():
        response = Response(build_sitemap(), mimetype="application/xml")
        response.headers["Cache-Control"] = "public, max-age=3600"
        return response

    @app.get("/robots.txt")
    def robots_txt():
        response = Response(build_robots(), mimetype="text/plain")
        response.headers["Cache-Control"] = "public, max-age=3600"
        return response
