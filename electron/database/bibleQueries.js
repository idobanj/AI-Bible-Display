// electron/database/bibleQueries.js

function findVerse(db, reference) {
  if (!reference || !reference.book) return null;

  const book = reference.book === 'Psalm' ? 'Psalms' : reference.book;
  const end = reference.endVerse || reference.startVerse;
  const verses = db.prepare(
    'SELECT book, chapter, verse, text FROM verses WHERE book = ? AND chapter = ? AND verse BETWEEN ? AND ? ORDER BY verse'
  ).all(book, reference.chapter, reference.startVerse, end);
  // Reject partial ranges so a missing final verse cannot silently be displayed.
  return verses.length === end - reference.startVerse + 1
    ? { reference: reference.label, verses } : null;
}

module.exports = { findVerse };
