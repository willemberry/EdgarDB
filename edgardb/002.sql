BEGIN IMMEDIATE;
-- Model ID and fixed length prevent silent mixing of incompatible encoders.
CREATE TABLE IF NOT EXISTS passage_vector(
 passage_id INTEGER PRIMARY KEY REFERENCES passage(id) ON DELETE CASCADE,
 model TEXT NOT NULL CHECK(model='signed-logtf-256-v1'),
 embedding BLOB NOT NULL CHECK(length(embedding)=1024)
);
CREATE TRIGGER IF NOT EXISTS update_text AFTER UPDATE OF section,body ON passage BEGIN
 INSERT INTO corpus(corpus,rowid,section,body) VALUES ('delete',old.id,old.section,old.body);
 INSERT INTO corpus(rowid,section,body) VALUES (new.id,new.section,new.body);
 DELETE FROM passage_vector WHERE passage_id=old.id;
END;
PRAGMA user_version=2;
COMMIT;
