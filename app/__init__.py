"""Flask 应用工厂：演示界面只需要 `create_app()` 一个入口。"""

from flask import Flask, jsonify, request, url_for
from pathlib import Path

from app.infer import Predictor

MAX_UPLOAD_MB = 8


def create_app(weights=None):
    app = Flask(__name__)
    app.json.ensure_ascii = False  # 接口里的中文直接可读，不转 \uXXXX

    # 模型懒加载：放到 extensions 里，整个进程共用一份
    # weights=None 时交给 resolve_weights 决定用 runs/ 还是仓库内的 weights/
    predictor = Predictor(weights=weights)
    app.extensions["predictor"] = predictor
    app.config.update(
        MAX_CONTENT_LENGTH=MAX_UPLOAD_MB * 1024 * 1024,
        WEIGHTS=str(predictor.weights),
    )

    from app.mp_api import mp
    from app.pages import pages
    from app.routes import web

    app.register_blueprint(web)
    app.register_blueprint(pages)
    app.register_blueprint(mp)  # 微信小程序专用 JSON 接口

    # 模板改动即时生效（默认仅在 debug 模式下才重载），便于手机端热更新样式/结构
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    app.jinja_env.auto_reload = True

    # -------- 静态资源缓存策略 -------- #
    # 手机端浏览器/微信内置浏览器对 static 下 js/css 的强缓存非常顽固，
    # 改完文件后真机仍然加载旧脚本（表现为图鉴详情 AI 面板不出现）。
    # 两条措施：1) 静态响应一律禁缓存；2) 模板引用带 mtime 版本戳，文件一变 URL 就变。
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
    static_root = Path(app.static_folder or "")

    @app.template_global()
    def asset(filename: str) -> str:
        """静态资源 URL + mtime 版本戳，强制真机拿到最新文件。"""
        try:
            version = int((static_root / filename).stat().st_mtime)
        except OSError:
            version = 0
        return url_for("static", filename=filename, v=version)

    @app.after_request
    def disable_static_cache(resp):
        if request.path.startswith("/static/"):
            resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
            resp.headers["Pragma"] = "no-cache"
            resp.headers["Expires"] = "0"
        return resp

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify(ok=False, error=f"图片超过 {MAX_UPLOAD_MB} MB，请压缩后再上传"), 413

    return app
