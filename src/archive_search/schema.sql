PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS documents (
 id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
 extension TEXT NOT NULL, mtime_ns INTEGER NOT NULL, size INTEGER NOT NULL,
 sha256 TEXT NOT NULL, body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS documents_hash ON documents(sha256);
CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(name, body, content='documents', content_rowid='id', tokenize='unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE IF NOT EXISTS vocabulary USING fts5vocab(search_index, 'row');
CREATE TRIGGER IF NOT EXISTS documents_ai AFTER INSERT ON documents BEGIN
 INSERT INTO search_index(rowid,name,body) VALUES(new.id,new.name,new.body);
END;
CREATE TRIGGER IF NOT EXISTS documents_ad AFTER DELETE ON documents BEGIN
 INSERT INTO search_index(search_index,rowid,name,body) VALUES('delete',old.id,old.name,old.body);
END;
CREATE TRIGGER IF NOT EXISTS documents_au AFTER UPDATE ON documents BEGIN
 INSERT INTO search_index(search_index,rowid,name,body) VALUES('delete',old.id,old.name,old.body);
 INSERT INTO search_index(rowid,name,body) VALUES(new.id,new.name,new.body);
END;
CREATE TABLE IF NOT EXISTS roots(path TEXT PRIMARY KEY);
