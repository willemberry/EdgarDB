BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS company(
 ticker TEXT PRIMARY KEY, cik INTEGER NOT NULL, name TEXT NOT NULL, sic TEXT, industry TEXT
);
CREATE INDEX IF NOT EXISTS company_cik ON company(cik);
CREATE TABLE IF NOT EXISTS filing(
 id TEXT PRIMARY KEY, cik INTEGER NOT NULL, form TEXT NOT NULL, filed TEXT NOT NULL,
 report TEXT, url TEXT NOT NULL, digest TEXT NOT NULL, sample INTEGER NOT NULL,
 ingested TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS history ON filing(cik,form,report DESC);
CREATE INDEX IF NOT EXISTS recent ON filing(filed DESC);
CREATE TABLE IF NOT EXISTS passage(
 id INTEGER PRIMARY KEY, filing TEXT REFERENCES filing ON DELETE CASCADE,
 section TEXT NOT NULL, body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS document ON passage(filing,id);
CREATE VIRTUAL TABLE IF NOT EXISTS corpus USING fts5(section,body,content='passage',content_rowid='id',tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS insert_text AFTER INSERT ON passage BEGIN
 INSERT INTO corpus(rowid,section,body) VALUES (new.id,new.section,new.body);
END;
CREATE TRIGGER IF NOT EXISTS remove_text AFTER DELETE ON passage BEGIN
 INSERT INTO corpus(corpus,rowid,section,body) VALUES ('delete',old.id,old.section,old.body);
END;
CREATE TABLE IF NOT EXISTS fact(
 cik INTEGER, metric TEXT, concept TEXT, unit TEXT, start TEXT NOT NULL,
 end TEXT, filed TEXT, accession TEXT, val TEXT, source TEXT, priority INTEGER,
 PRIMARY KEY(cik,metric,unit,start,end,accession,concept)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS vintage ON fact(cik,unit,end,filed);
CREATE TABLE IF NOT EXISTS checkpoint(cik INTEGER PRIMARY KEY, checked TEXT, last_filed TEXT);
PRAGMA user_version=1;
COMMIT;
