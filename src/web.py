import os
import secrets
from authlib.integrations.flask_client import OAuth
from authlib.integrations.base_client.errors import OAuthError
from requests import RequestException
from joserfc.errors import JoseError
from flask import Flask, request, jsonify, render_template, redirect, session, url_for
from sqlalchemy.exc import OperationalError
from werkzeug.exceptions import HTTPException
from . import services as svc
from .db import ROOT, database, migrate
from .recommend import recommend, gemini


def create_app(options=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE_URL=os.getenv("DATABASE_URL")
        or "sqlite:///" + str(ROOT / "instance" / "study.sqlite"),
        SECRET_KEY=os.getenv("SECRET_KEY"),
        PUBLIC_ORIGIN=(os.getenv("PUBLIC_ORIGIN") or os.getenv("RENDER_EXTERNAL_URL", "")).rstrip("/"),
        GOOGLE_CLIENT_ID=os.getenv("GOOGLE_CLIENT_ID", "").strip(),
        GOOGLE_CLIENT_SECRET=os.getenv("GOOGLE_CLIENT_SECRET", "").strip(),
        MAX_CONTENT_LENGTH=16_384,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    app.config.update(options or {})
    cfg = app.config
    (ROOT / "instance").mkdir(exist_ok=True)
    if not cfg["SECRET_KEY"]:
        if cfg["PUBLIC_ORIGIN"]:
            raise RuntimeError("Set SECRET_KEY for a public deployment.")
        file = ROOT / "instance" / "secret"
        try:
            with file.open("x") as out:
                file.chmod(0o600)
                out.write(secrets.token_hex(32))
        except FileExistsError:
            pass
        cfg["SECRET_KEY"] = file.read_text()
    cfg["SESSION_COOKIE_SECURE"] = cfg["PUBLIC_ORIGIN"].startswith("https://")
    engine = database(cfg["DATABASE_URL"])
    migrate(engine)
    app.extensions["db"] = engine
    app.extensions["choose"] = gemini(
        None if app.testing else os.getenv("GEMINI_API_KEY"),
        os.getenv("GEMINI_MODEL") or "gemini-3.1-flash-lite",
    )
    google = OAuth(app).register(
        "google",
        client_id=cfg["GOOGLE_CLIENT_ID"],
        client_secret=cfg["GOOGLE_CLIENT_SECRET"],
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email", "timeout": 8},
    )
    app.extensions["google_provider"] = google

    def token():
        auth = request.headers.get("Authorization", "")
        return (
            auth[7:]
            if auth.startswith("Bearer ")
            else request.cookies.get("study_session", "")
        )

    def user(c):
        person = svc.identity(c, token())
        if not person:
            raise svc.Problem(401, "Влезте в профила си.")
        return person

    def set_login(c, uid, response):
        svc.revoke(c, token())
        response.set_cookie(
            "study_session",
            svc.issue_session(c, uid),
            max_age=86400,
            httponly=True,
            secure=cfg["SESSION_COOKIE_SECURE"],
            samesite="Lax",
            path="/",
        )
        return response

    def data():
        payload = request.get_json()
        if not isinstance(payload, dict):
            raise svc.Problem(400, "Очаква се JSON обект.")
        return payload

    @app.before_request
    def validate_request():
        if request.method in ("POST", "PATCH", "DELETE", "PUT"):
            if not request.is_json:
                raise svc.Problem(415, "Заявката трябва да е JSON.")
            origin = request.headers.get("Origin")
            if origin and origin != (
                cfg["PUBLIC_ORIGIN"] or request.host_url.rstrip("/")
            ):
                raise svc.Problem(403, "Невалиден произход на заявката.")

    @app.after_request
    def headers(response):
        response.headers.update(
            {
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "same-origin",
                "Content-Security-Policy": "default-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            }
        )
        if request.path.startswith(("/api", "/auth")):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(svc.Problem)
    def problem(err):
        return jsonify(error=str(err)), err.status

    @app.errorhandler(OperationalError)
    def db_error(_):
        return jsonify(error="Връзката с базата е временно недостъпна."), 503

    @app.errorhandler(HTTPException)
    def http_error(err):
        return jsonify(error="Заявката не може да бъде изпълнена."), err.code

    @app.get("/")
    def index():
        return render_template(
            "index.html",
            google_enabled=bool(
                cfg["GOOGLE_CLIENT_ID"] and cfg["GOOGLE_CLIENT_SECRET"]
            ),
        )

    @app.get("/health")
    def health():
        with engine.connect() as c:
            c.exec_driver_sql("SELECT 1")
        return {"status": "ok"}

    @app.get("/api/me")
    def me():
        with engine.connect() as c:
            person = svc.identity(c, token())
            return {"user": dict(person) if person else None}

    @app.post("/api/auth/<action>")
    def auth(action):
        with engine.begin() as c:
            if action == "logout":
                svc.revoke(c, token())
                session.clear()
                response = jsonify(ok=True)
                response.delete_cookie("study_session")
                return response
            if action not in ("register", "login"):
                raise svc.Problem(404, "Непознато действие.")
            fn = svc.register if action == "register" else svc.login
            uid = fn(c, data())
            return set_login(c, uid, jsonify(id=uid))

    @app.get("/auth/google")
    def google_start():
        if not cfg["GOOGLE_CLIENT_ID"] or not cfg["GOOGLE_CLIENT_SECRET"]:
            return redirect("/?auth=unavailable")
        callback = (
            (cfg["PUBLIC_ORIGIN"] + "/auth/google/callback")
            if cfg["PUBLIC_ORIGIN"]
            else url_for("google_callback", _external=True)
        )
        try:
            return google.authorize_redirect(callback)
        except (OAuthError, RequestException):
            return redirect("/?auth=unavailable")

    @app.get("/auth/google/callback")
    def google_callback():
        try:
            claims = google.authorize_access_token()["userinfo"]
            with engine.begin() as c:
                if c.dialect.name == "sqlite":
                    c.exec_driver_sql("BEGIN IMMEDIATE")
                current = svc.identity(c, token())
                uid = svc.google_user(c, claims, current["id"] if current else None)
                return set_login(c, uid, redirect("/"))
        except svc.Problem as err:
            return redirect("/?auth=" + ("link" if err.status == 409 else "denied"))
        except (OAuthError, JoseError, KeyError, RequestException, ValueError):
            return redirect("/?auth=denied")

    @app.get("/api/courses")
    def courses():
        with engine.connect() as c:
            user(c)
            return jsonify(svc.courses(c))

    @app.route("/api/groups", methods=["GET", "POST"])
    def groups():
        with engine.begin() as c:
            uid = user(c)["id"]
            if request.method == "GET":
                result = svc.groups(c, uid)
                if request.args.get("mine") == "1":
                    result = [g for g in result if g["joined"]]
                return jsonify(result)
            return svc.create_group(c, uid, data()), 201

    @app.patch("/api/groups/<gid>")
    def edit(gid):
        with engine.begin() as c:
            return svc.edit_group(c, user(c)["id"], gid, data())

    @app.post("/api/groups/<gid>/join")
    def join(gid):
        with engine.begin() as c:
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("BEGIN IMMEDIATE")
            return svc.join(c, user(c)["id"], gid)

    @app.post("/api/groups/<gid>/sessions")
    def schedule(gid):
        with engine.begin() as c:
            return svc.schedule(c, user(c)["id"], gid, data()), 201

    @app.get("/api/sessions")
    def sessions():
        with engine.connect() as c:
            return jsonify(svc.upcoming(c, user(c)["id"]))

    @app.post("/api/recommendations")
    def suggest():
        with engine.connect() as c:
            uid = user(c)["id"]
        return recommend(engine, uid, data(), app.extensions["choose"])

    return app
