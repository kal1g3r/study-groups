from datetime import datetime
import hashlib
import re
import secrets
import time
from uuid import uuid4

from werkzeug.security import generate_password_hash, check_password_hash
from .db import run, rows


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def field(data, key, limit=120):
    value = data.get(key)
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise Problem(400, "Попълнете коректно полето: " + key)
    return value.strip()


def email_address(data):
    email = field(data, "email", 254).lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise Problem(400, "Въведете валиден имейл.")
    return email


def register(c, data):
    email = email_address(data)
    password = data.get("password")
    if not isinstance(password, str) or not 10 <= len(password) <= 128:
        raise Problem(400, "Изберете парола от 10 до 128 знака.")
    uid = uuid4().hex
    result = run(
        c,
        """INSERT INTO users (id,email,password_hash) VALUES (:id,:email,:pw)
        ON CONFLICT (email) DO NOTHING""",
        id=uid,
        email=email,
        pw=generate_password_hash(password),
    )
    if not result.rowcount:
        raise Problem(409, "За този адрес вече има акаунт.")
    return uid


def login(c, data):
    email = email_address(data)
    password = data.get("password")
    user = (
        run(c, "SELECT * FROM users WHERE email=:email", email=email).mappings().first()
    )
    if (
        not user
        or not user["password_hash"]
        or not isinstance(password, str)
        or len(password) > 128
        or not check_password_hash(user["password_hash"], password)
    ):
        raise Problem(401, "Невалиден имейл или парола.")
    return user["id"]


def google_user(c, claims, current=None):
    if claims.get("email_verified") is not True or not claims.get("sub"):
        raise Problem(403, "Google трябва да потвърди имейл адреса.")
    email = email_address(claims)
    sub = claims["sub"]
    known = run(c, "SELECT id FROM users WHERE google_sub=:sub", sub=sub).scalar()
    if known:
        return known
    uid = uuid4().hex
    run(
        c,
        """INSERT INTO users (id,email,google_sub) VALUES (:id,:email,:sub)
      ON CONFLICT DO NOTHING""",
        id=uid,
        email=email,
        sub=sub,
    )
    lock = " FOR UPDATE" if c.dialect.name == "postgresql" else ""
    row = (
        run(c, "SELECT * FROM users WHERE email=:email" + lock, email=email)
        .mappings()
        .one()
    )
    if row["google_sub"] == sub:
        return row["id"]
    if row["google_sub"] or row["id"] != current:
        raise Problem(409, "Влезте с паролата си, след което изберете „Свържи Google“.")
    run(c, "UPDATE users SET google_sub=:sub WHERE id=:id", sub=sub, id=current)
    return current


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue_session(c, user):
    token = secrets.token_urlsafe(32)
    run(
        c,
        "INSERT INTO login_sessions VALUES (:d,:u,:e)",
        d=digest(token),
        u=user,
        e=int(time.time()) + 86400,
    )
    return token


def identity(c, token):
    return (
        run(
            c,
            """SELECT users.id,users.email FROM login_sessions JOIN users ON users.id=user_id
        WHERE digest=:d AND expires>:now""",
            d=digest(token),
            now=int(time.time()),
        )
        .mappings()
        .first()
    )


def revoke(c, token):
    run(c, "DELETE FROM login_sessions WHERE digest=:d", d=digest(token))


def courses(c):
    return rows(c, "SELECT id,title FROM courses ORDER BY title")


def groups(c, user):
    return rows(
        c,
        """SELECT g.id, g.owner_id, g.course_id, g.title, g.description, g.is_open, courses.title AS course,
        (SELECT COUNT(*) FROM memberships a WHERE a.group_id=g.id) AS members,
        CASE WHEN m.user_id IS NULL THEN 0 ELSE 1 END AS joined
        FROM study_groups g JOIN courses ON courses.id=g.course_id
        LEFT JOIN memberships m ON m.group_id=g.id AND m.user_id=:u
        WHERE g.is_open=1 OR m.user_id IS NOT NULL ORDER BY courses.title,g.title,g.id""",
        u=user,
    )


def group_fields(c, data):
    title = field(data, "title", 80)
    description = field(data, "description", 500)
    course = field(data, "course_id")
    if not run(c, "SELECT id FROM courses WHERE id=:id", id=course).scalar():
        raise Problem(400, "Изберете съществуваща дисциплина.")
    opened = data.get("is_open", True)
    if type(opened) is not bool:
        raise Problem(400, "Посочете дали групата е отворена.")
    return dict(title=title, description=description, course=course, opened=int(opened))


def create_group(c, user, data):
    params = group_fields(c, data)
    gid = uuid4().hex
    run(
        c,
        "INSERT INTO study_groups (id,owner_id,course_id,title,description,is_open) VALUES (:id,:u,:course,:title,:description,:opened)",
        id=gid,
        u=user,
        **params,
    )
    run(c, "INSERT INTO memberships VALUES (:g,:u)", g=gid, u=user)
    return {"id": gid}


def owner(c, user, gid):
    found = run(c, "SELECT owner_id FROM study_groups WHERE id=:g", g=gid).scalar()
    if found != user:
        raise Problem(403, "Само собственикът може да променя тази група.")


def edit_group(c, user, gid, data):
    owner(c, user, gid)
    run(
        c,
        """UPDATE study_groups SET title=:title,description=:description,course_id=:course,
           is_open=:opened WHERE id=:id""",
        id=gid,
        **group_fields(c, data),
    )
    return {"id": gid}


def join(c, user, gid):
    # Serialize joining with a concurrent edit that closes the group.
    lock = " FOR UPDATE" if c.dialect.name == "postgresql" else ""
    opened = run(
        c, "SELECT is_open FROM study_groups WHERE id=:g" + lock, g=gid
    ).scalar()
    if opened != 1:
        raise Problem(409, "Тази група не приема нови членове.")
    run(
        c,
        """INSERT INTO memberships VALUES (:g,:u) ON CONFLICT DO NOTHING""",
        g=gid,
        u=user,
    )
    return {"id": gid}


def schedule(c, user, gid, data):
    owner(c, user, gid)
    topic = field(data, "topic", 120)
    try:
        date = datetime.fromisoformat(field(data, "starts_at"))
        if date.tzinfo is None or date.timestamp() <= time.time():
            raise ValueError
    except (ValueError, OverflowError):
        raise Problem(400, "Изберете бъдеща дата и час с часова зона.")
    mid = uuid4().hex
    result = run(
        c,
        """INSERT INTO meetings VALUES (:id,:g,:t,:s)
        ON CONFLICT (group_id,starts_at) DO NOTHING""",
        id=mid,
        g=gid,
        t=topic,
        s=int(date.timestamp()),
    )
    if not result.rowcount:
        raise Problem(409, "Вече има сесия в този час.")
    return {"id": mid}


def upcoming(c, user):
    return rows(
        c,
        """SELECT s.id,s.topic,s.starts_at,g.title AS group_title FROM meetings s
        JOIN memberships m ON m.group_id=s.group_id JOIN study_groups g ON g.id=s.group_id
        WHERE m.user_id=:u AND s.starts_at>:now ORDER BY s.starts_at,s.id""",
        u=user,
        now=int(time.time()),
    )
