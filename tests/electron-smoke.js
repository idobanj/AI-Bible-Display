const assert = require('node:assert/strict');
const Database = require('better-sqlite3');
const { ensureVerseSearch } = require('../electron/database/database');
const { findVerse } = require('../electron/database/bibleQueries');
const { searchQuotation } = require('../electron/services/quotationSearch');
const db = new Database(':memory:');
db.exec('CREATE TABLE verses(book TEXT NOT NULL, chapter INTEGER NOT NULL, verse INTEGER NOT NULL, text TEXT NOT NULL, PRIMARY KEY(book, chapter, verse))');
db.prepare('INSERT INTO verses VALUES (?, ?, ?, ?)').run(
  'John', 3, 16, 'For God so loved the world, that he gave his only begotten Son'
);
ensureVerseSearch(db);
assert.equal(findVerse(db, { book: 'John', chapter: 3, startVerse: 16, endVerse: 16, label: 'John 3:16' }).verses.length, 1);
assert.equal(searchQuotation(db, 'For God so loved the world that he gave his only begotten Son').verse.reference, 'John 3:16');
db.close();
process.stdout.write('Electron SQLite and FTS5 smoke test passed.\n');
