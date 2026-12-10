"""Idempotent sample catalogue; no account with a shared password is created."""

from .web import create_app
from .db import run


def seed(c):
    run(
        c,
        "INSERT INTO users (id,email) VALUES ('catalogue','catalogue@demo.invalid') ON CONFLICT DO NOTHING",
    )
    for gid, course, title, description in [
        (
            "a" * 32,
            "math",
            "Граници и производни",
            "Решаваме задачи за граници на функции и производни.",
        ),
        (
            "b" * 32,
            "web",
            "Уеб лаборатория",
            "Упражняваме REST API, JavaScript и HTTP.",
        ),
        (
            "c" * 32,
            "java",
            "Java клуб",
            "Работим върху Spring Boot и релационни бази данни.",
        ),
    ]:
        run(
            c,
            "INSERT INTO study_groups VALUES (:g,'catalogue',:c,:t,:d,1) ON CONFLICT DO NOTHING",
            g=gid,
            c=course,
            t=title,
            d=description,
        )
        run(
            c,
            "INSERT INTO memberships VALUES (:g,'catalogue') ON CONFLICT DO NOTHING",
            g=gid,
        )


if __name__ == "__main__":
    with create_app().extensions["db"].begin() as connection:
        seed(connection)
