const test = require('node:test');
const assert = require('node:assert/strict');
const { DatabaseSync } = require('node:sqlite');
const { ensureVerseSearch } = require('../electron/database/database');
const { findVerse } = require('../electron/database/bibleQueries');
const { searchQuotation } = require('../electron/services/quotationSearch');
const { createTranscriptProcessor } = require('../electron/services/transcriptProcessor');

test('indexed quotation search and exact lookup on the KJV', () => {
  const db = new DatabaseSync(':memory:');
  // Adapt the transaction helper used by better-sqlite3 to the built-in test driver.
  db.transaction = fn => () => {
    db.exec('BEGIN');
    try { fn(); db.exec('COMMIT'); } catch (e) { db.exec('ROLLBACK'); throw e; }
  };
  db.exec('CREATE TABLE verses(book TEXT NOT NULL, chapter INTEGER NOT NULL, verse INTEGER NOT NULL, text TEXT NOT NULL, PRIMARY KEY(book, chapter, verse))');
  const insert = db.prepare('INSERT INTO verses VALUES (?, ?, ?, ?)');
  db.exec('BEGIN');
  for (const b of require('../electron/database/assets/kjv.json')) {
    b.chapters.forEach((chapter, ci) => chapter.forEach((text, vi) => insert.run(b.name, ci + 1, vi + 1,
      text.replace(/\s*\{[^}]*:[^}]*\}\s*/g, ' ').replace(/\{([^}]+)\}/g, '$1'))));
  }
  db.exec('COMMIT');
  ensureVerseSearch(db);
  const ref = { book: 'Psalm', chapter: 23, startVerse: 1, endVerse: 1, label: 'Psalm 23:1' };
  assert.equal(findVerse(db, ref)?.verses[0].book, 'Psalms');
  assert.equal(findVerse(db, { ...ref, endVerse: 999 }), null);
  const match = searchQuotation(db, 'For God so loved the world that he gave his only begotten Son');
  assert.equal(match?.verse.reference, 'John 3:16');
  assert.equal(match?.matchKind, 'quotation');
  assert.equal(searchQuotation(db, 'thank you everyone'), null);
  assert.equal(searchQuotation(db, 'The new covenant is better', { book: 'Hebrews', chapter: 8 }), null);
  assert.equal(searchQuotation(db, 'the mediator of a better covenant', { book: 'Hebrews', chapter: 8 })?.verse.reference, 'Hebrews 8:6');
  const processor = createTranscriptProcessor(db);
  processor.reset();
  assert.equal(processor.process('John chapter three').verse, null);
  assert.equal(processor.process('verse sixteen').verse?.reference, 'John 3:16');
  assert.equal(processor.process('verse seventeen').verse?.reference, 'John 3:17');
  assert.equal(processor.process('ordinary speech').verse, null);
  processor.reset();
  assert.equal(processor.process('John 3:99').verse, null);
  assert.equal(processor.process('For God so loved the world that he gave his only begotten Son').matchKind, 'quotation');
  processor.reset();
  db.close();
});
