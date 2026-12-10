CREATE TABLE users (
 id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, password_hash TEXT, google_sub TEXT UNIQUE
);
CREATE TABLE login_sessions (
 digest TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), expires BIGINT NOT NULL
);
CREATE TABLE courses (id TEXT PRIMARY KEY, title TEXT NOT NULL UNIQUE);
CREATE TABLE study_groups (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id), course_id TEXT NOT NULL REFERENCES courses(id),
 title TEXT NOT NULL, description TEXT NOT NULL, is_open INTEGER NOT NULL CHECK (is_open IN (0,1))
);
CREATE TABLE memberships (
 group_id TEXT NOT NULL REFERENCES study_groups(id), user_id TEXT NOT NULL REFERENCES users(id),
 PRIMARY KEY (group_id,user_id)
);
CREATE TABLE meetings (
 id TEXT PRIMARY KEY, group_id TEXT NOT NULL REFERENCES study_groups(id), topic TEXT NOT NULL,
 starts_at BIGINT NOT NULL, UNIQUE (group_id, starts_at)
);
CREATE INDEX meetings_time ON meetings(starts_at);
CREATE INDEX memberships_user ON memberships(user_id);
INSERT INTO courses VALUES ('math','Висша математика'),('web','Програмиране за Интернет'),('java','Съвременни Java технологии'),('vision','Компютърно зрение');
