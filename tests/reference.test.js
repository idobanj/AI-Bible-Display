const test = require('node:test');
const assert = require('node:assert/strict');
const parser = require('../electron/services/referenceParser');

test('parses complete spoken and written references', () => {
  const cases = [
    ['John 3:16', 'John 3:16'],
    ['John chapter three verse sixteen', 'John 3:16'],
    ['John chapter twenty one verse fifteen', 'John 21:15'],
    ['First Corinthians chapter thirteen verse four', '1 Corinthians 13:4'],
    ['John three sixteen', 'John 3:16'],
    ['Psalms one hundred and nineteen verse one hundred and five', 'Psalm 119:105'],
    ["Acts chapter 16 and I am reading from verse 23", 'Acts 16:23'],
    ['Jude verse 24', 'Jude 1:24'],
    ['Jude 1:24', 'Jude 1:24'],
    ['Jude 14 to 16', 'Jude 1:14-16'],
    ['John 3:16-18', 'John 3:16-18'],
    ['John chapter three verses twenty one through twenty three', 'John 3:21-23'],
    ['John 3:16 and Romans 8:28', 'Romans 8:28']
  ];
  for (const [input, expected] of cases) {
    parser.resetActiveContext();
    assert.equal(parser.parseBibleReference(input)?.label, expected, input);
  }
});

test('incomplete references do not default to verse one', () => {
  parser.resetActiveContext();
  for (const input of ['John', 'John chapter 3', 'John chapter three verse', 'John 3:']) {
    assert.equal(parser.parseBibleReference(input), null, input);
  }
  assert.equal(parser.getActiveContext().book, null);
});

test('supports context and split references without returning an old match', () => {
  parser.resetActiveContext();
  assert.equal(parser.parseBibleReference('John chapter three'), null);
  assert.equal(parser.parseBibleReference('John chapter three verse sixteen', null,
    { minEnd: 'John chapter three '.length })?.label, 'John 3:16');
  assert.equal(parser.parseBibleReference('verse seventeen')?.label, 'John 3:17');
  assert.equal(parser.parseBibleReference('John 3:16', null, { minEnd: 20 }), null);
  parser.resetActiveContext();
  assert.equal(parser.parseBibleReference('First Corinthians chapter thirteen. Verse four.')?.label, '1 Corinthians 13:4');
  assert.equal(parser.parseBibleReference('Matthew chapter five. Verses three to twelve.')?.label, 'Matthew 5:3-12');
});

test('rejected references do not alter the active context', () => {
  parser.resetActiveContext();
  parser.parseBibleReference('John 3:16');
  assert.equal(parser.parseBibleReference('Romans 99:1', null, { validate: () => false }), null);
  assert.equal(parser.getActiveContext().book, 'John');
});

test('all canonical book names can be parsed', () => {
  const books = require('../electron/database/assets/kjv.json');
  for (const book of books) {
    parser.resetActiveContext();
    const ref = parser.parseBibleReference(book.name + ' 1:1');
    assert.ok(ref, book.name);
    assert.equal(ref.chapter, 1, book.name);
    assert.equal(ref.startVerse, 1, book.name);
  }
});
