// Read benchmark cases from stdin and evaluate the same reference parser.
const fs = require('node:fs');
const { parseBibleReference, resetActiveContext } = require('../electron/services/referenceParser');
const books = require('../electron/database/assets/kjv.json');
const chapters = new Map(books.map(b => [b.name === 'Psalms' ? 'Psalm' : b.name, b.chapters]));
function validate(ref) {
  const chapter = chapters.get(ref.book)?.[ref.chapter - 1];
  return !!chapter && ref.startVerse >= 1 && ref.endVerse <= chapter.length;
}
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const results = cases.map(item => {
  resetActiveContext();
  let recent = '', detected = null;
  for (const text of item.segments) {
    const prefix = recent ? recent + ' ' : '';
    const combined = prefix + text;
    const ref = parseBibleReference(combined, null, { minEnd: prefix.length, validate })
      || parseBibleReference(text, null, { validate });
    if (ref) detected = ref.label;
    recent = combined.split(/\s+/).slice(-40).join(' ');
  }
  const expected = item.reference.replace(/^Psalms /i, 'Psalm ');
  return { ...item, detected, correct: (detected || '') === expected };
});
process.stdout.write(JSON.stringify(results));
