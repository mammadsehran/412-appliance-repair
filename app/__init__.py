import time

from flask import Flask, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from . import analytics, config, helpers, seo
from .db import close_db, init_db, standalone

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; "
       "manifest-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")


def create_app():
    app = Flask(__name__, static_folder=seo.STATIC_DIR, static_url_path='/static', template_folder='../templates')
    app.config.update(
        MAX_CONTENT_LENGTH=20 * 1024, MAX_FORM_PARTS=40, MAX_FORM_MEMORY_SIZE=20 * 1024,
        SEND_FILE_MAX_AGE_DEFAULT=7 * 86400 if config.IS_PROD else 0,
        ASSET_V=format(int(time.time()), 'x'), JSON_AS_ASCII=False,
    )
    app.jinja_env.trim_blocks = False
    # PythonAnywhere (and any reverse proxy) puts the real client in X-Forwarded-For
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.teardown_appcontext(close_db)
    helpers.register(app)
    init_db()

    from .public import bp as public_bp
    from .admin import bp as admin_bp
    app.register_blueprint(public_bp)
    app.register_blueprint(admin_bp)

    @app.after_request
    def secure(resp):
        h = resp.headers
        h['Content-Security-Policy'] = CSP + ('; upgrade-insecure-requests' if config.IS_PROD else '')
        h['X-Content-Type-Options'] = 'nosniff'
        h['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        h['Cross-Origin-Opener-Policy'] = 'same-origin'
        h['Cross-Origin-Resource-Policy'] = 'same-origin'
        h['X-Frame-Options'] = 'DENY'
        h['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()'
        if config.IS_PROD:
            h['Strict-Transport-Security'] = 'max-age=63072000; includeSubDomains'
        h.pop('Server', None)
        return resp

    def err(code, title, msg):
        return render_template('error.html', meta={'title': title + ' | ' + config.BUSINESS['name'], 'noindex': True,
                                                   'canonical': seo.abs_url(request.path), 'description': '', 'ogType': 'website'},
                               ld=[], code=code, message=msg), code

    @app.errorhandler(404)
    def e404(e):
        return err(404, 'Page not found', 'We could not find that page.')

    @app.errorhandler(413)
    def e413(e):
        return err(413, 'Too large', 'That request was too large.')

    @app.errorhandler(500)
    def e500(e):
        return err(500, 'Error', 'Please try again in a moment or call us.')

    from .bootstrap import ensure_owner
    ensure_owner()

    # light housekeeping on startup (cheap; PythonAnywhere has no background threads)
    db = standalone()
    try:
        analytics.purge_old(db)
        db.run('DELETE FROM sessions WHERE expires_at < ?', int(time.time() * 1000))
        db.run("DELETE FROM audit_log WHERE ts < datetime('now','-730 days')")
        db.run('DELETE FROM ratelimit WHERE window_start < ?', int(time.time()) - 86400)
        db.run('DELETE FROM flashes WHERE ts < ?', int(time.time() * 1000) - 3600000)
    finally:
        db.con.close()
    return app
