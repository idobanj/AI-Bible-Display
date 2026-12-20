// Spoken reference parsing. Keep token boundaries intact when reading numbers.
module.exports = function createReferenceEngine(aliases, singleChapterBooks) {
  const small = {
    zero: 0, one: 1, first: 1, two: 2, second: 2, three: 3, third: 3,
    four: 4, fourth: 4, five: 5, fifth: 5, six: 6, sixth: 6,
    seven: 7, seventh: 7, eight: 8, eighth: 8, nine: 9, ninth: 9,
    ten: 10, tenth: 10, eleven: 11, twelve: 12, thirteen: 13,
    fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19
  };
  const tens = { twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90 };
  const escape = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const books = new RegExp('\\b(' + Object.keys(aliases).sort((a, b) => b.length - a.length).map(escape).join('|') + ')\\b', 'gi');
  const chapterWords = new Set(['chapter', 'chapters', 'ch', 'c']);
  const verseWords = new Set(['verse', 'verses', 'v', 'vs', 'ver']);
  const rangeWords = new Set(['-', '–', '—', 'to', 'through', 'thru', 'until', 'dash']);
  const separators = new Set([',', '.', ';']);
  let context = { book: null, chapter: null, lastUpdated: 0 };

  function tokensFrom(text, offset) {
    return Array.from(text.slice(offset).matchAll(/\d+(?:st|nd|rd|th)?|[a-z]+|[:.,;–—-]/gi),
      m => ({ value: m[0].toLowerCase(), end: offset + m.index + m[0].length }));
  }
  function readNumber(ts, i) {
    const word = ts[i]?.value;
    if (!word) return null;
    if (/^\d+(?:st|nd|rd|th)?$/.test(word)) return { value: parseInt(word, 10), next: i + 1 };
    let value, next = i + 1;
    if (Object.hasOwn(tens, word)) {
      value = tens[word];
      const j = ts[next]?.value === '-' ? next + 1 : next;
      const unit = small[ts[j]?.value];
      if (unit >= 1 && unit <= 9) { value += unit; next = j + 1; }
    } else if (Object.hasOwn(small, word)) {
      value = small[word];
      if (value >= 1 && value <= 9 && ts[next]?.value === 'hundred') {
        value *= 100;
        next++;
        const j = ts[next]?.value === 'and' ? next + 1 : next;
        const rest = readNumber(ts, j);
        if (rest && rest.value > 0 && rest.value < 100) { value += rest.value; next = rest.next; }
      }
    } else return null;
    return { value, next };
  }
  function parseTail(ts, book, contextualChapter = null, verseOnly = false) {
    let i = 0;
    while (separators.has(ts[i]?.value)) i++;
    const explicitChapter = chapterWords.has(ts[i]?.value);
    if (explicitChapter) { i++; if (ts[i]?.value === '.') i++; }
    let chapter, verse;
    if (verseOnly || (singleChapterBooks.has(book) && !explicitChapter && !verseWords.has(ts[i]?.value))) {
      chapter = verseOnly ? contextualChapter : 1;
      verse = readNumber(ts, i);
      if (!verseOnly && verse && ts[verse.next]?.value === ':') {
        chapter = verse.value;
        verse = readNumber(ts, verse.next + 1);
      }
    } else if (verseWords.has(ts[i]?.value) && singleChapterBooks.has(book)) {
      chapter = 1;
      i++;
      if (ts[i]?.value === '.') i++;
      verse = readNumber(ts, i);
    } else {
      const ch = readNumber(ts, i);
      if (!ch) return null;
      chapter = ch.value;
      i = ch.next;
      if (ts[i]?.value === ':' || (ts[i]?.value === '.' && readNumber(ts, i + 1))) i++;
      else {
        // Permit common phrases between the chapter and verse.
        let j = i;
        while (j < Math.min(i + 12, ts.length) && !verseWords.has(ts[j]?.value)) {
          if (chapterWords.has(ts[j]?.value) || /\d/.test(ts[j]?.value || '')) break;
          j++;
        }
        if (verseWords.has(ts[j]?.value)) {
          i = j + 1;
          if (ts[i]?.value === '.') i++;
        } else {
          // Without a verse marker accept only an adjacent number.
          if (j !== i && !readNumber(ts, i)) return null;
        }
      }
      verse = readNumber(ts, i);
    }
    if (!chapter || !verse || verse.value < 1 || chapter < 1) return null;
    i = verse.next;
    let endVerse = verse.value;
    if (rangeWords.has(ts[i]?.value)) {
      const end = readNumber(ts, i + 1);
      if (end) { endVerse = end.value; i = end.next; }
      else if (ts[i]?.value !== 'to' && ts[i]?.value !== 'until') return null;
    }
    if (chapter > 150 || verse.value > 176 || endVerse < verse.value || endVerse > 176) return null;
    const label = `${book} ${chapter}:${verse.value}` + (endVerse !== verse.value ? `-${endVerse}` : '');
    return { reference: { book, chapter, startVerse: verse.value, endVerse, label }, end: ts[i - 1].end };
  }
  function getActiveContext() {
    if (Date.now() - context.lastUpdated > 600000) resetActiveContext();
    return { ...context };
  }
  function setActiveContext(book, chapter) { context = { book, chapter, lastUpdated: Date.now() }; }
  function resetActiveContext() { context = { book: null, chapter: null, lastUpdated: 0 }; }
  function parseBibleReference(text, contextOverride = null, options = {}) {
    if (typeof text !== 'string' || !text.trim()) return null;
    const candidates = [];
    books.lastIndex = 0;
    let match, foundBook = false;
    while ((match = books.exec(text))) {
      foundBook = true;
      const result = parseTail(tokensFrom(text, books.lastIndex), aliases[match[1].toLowerCase()]);
      if (result) candidates.push(result);
    }
    const active = contextOverride || getActiveContext();
    if (!foundBook && active?.book && active.chapter) {
      const ts = tokensFrom(text, 0);
      for (let i = 0; i < ts.length; i++) {
        let result = null;
        if (chapterWords.has(ts[i].value)) {
          result = parseTail(ts.slice(i), active.book);
        } else if (verseWords.has(ts[i].value)) {
          const j = ts[i + 1]?.value === '.' ? i + 2 : i + 1;
          result = parseTail(ts.slice(j), active.book, active.chapter, true);
        }
        if (result) candidates.push(result);
      }
    }
    const valid = candidates.filter(c => c.end > (options.minEnd || 0) && (!options.validate || options.validate(c.reference)));
    const ref = valid.at(-1)?.reference;
    if (!ref) return null;
    if (options.updateContext !== false) setActiveContext(ref.book, ref.chapter);
    return ref;
  }
  return { parseBibleReference, BOOK_ALIASES: aliases, setActiveContext, getActiveContext, resetActiveContext };
};
