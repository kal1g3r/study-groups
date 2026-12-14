"""AC-3: an optional database column must not change the catalogue API."""

from sqlalchemy import text


def extend_test_table(app):
    # Only the disposable SQLite file or PostgreSQL schema from the fixture.
    with app.extensions["db"].begin() as conn:
        conn.execute(text("ALTER TABLE study_groups ADD COLUMN extra_test_field TEXT"))


def create_group(owner):
    response = owner.post(
        "/api/groups",
        json={"course_id": "math", "title": "ЛААГ", "description": "Матрици"},
    )
    assert response.status_code == 201


def test_create_after_optional_column(app, people):
    extend_test_table(app)
    create_group(people[0])


def test_catalogue_fields_are_explicit(app, people):
    owner, student = people
    create_group(owner)
    extend_test_table(app)
    fields = {
        "id", "owner_id", "course_id", "title", "description", "is_open",
        "course", "members", "joined",
    }
    for client, path in [(student, "/api/groups"), (owner, "/api/groups?mine=1")]:
        result = client.get(path)
        assert result.status_code == 200
        assert set(result.json[0]) == fields
