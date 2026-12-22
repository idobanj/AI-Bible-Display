const STOP = new Set(('a an and are as at be been but by for from had has hath have he her him his i in is it its me my not of on or our shall she that the their them there these they this thy to unto was we were will with ye you your').split(' '));
const words = text => (text.toLowerCase().match(/[a-z0-9]+/g) || []);
const content = tokens => [...new Set(tokens.filter(w => w.length > 2 && !STOP.has(w)))];

function scoreWindow(q, verse) {
  const v = words(verse);
  if (q.length < 6 || v.length < 5) return 0;
  const qs = new Set(content(q));
  const vs = new Set(content(v));
  let shared = 0;
  for (const w of qs) if (vs.has(w)) shared++;
  if (shared < 3) return 0;
  // Longest shared consecutive run rewards the order of the words.
  let prev = new Array(v.length + 1).fill(0), longest = 0;
  for (const w of q) {
    const row = new Array(v.length + 1).fill(0);
    for (let j = 1; j <= v.length; j++) {
      if (w === v[j - 1]) {
        row[j] = prev[j - 1] + 1;
        longest = Math.max(longest, row[j]);
      }
    }
    prev = row;
  }
  if (longest < 4) return 0;
  return 0.55 * (shared / qs.size) + 0.45 * Math.min(1, longest / Math.min(q.length, v.length));
}

function scoreQuote(query, verse) {
  const tokens = words(query).slice(-32);
  return Math.max(...[8, 14, 24, 32].map(n => scoreWindow(tokens.slice(-n), verse)));
}

function searchQuotation(db, text, context = null) {
  const q = words(text).slice(-32);
  const terms = content(q).sort((a, b) => b.length - a.length).slice(0, 12);
  if (q.length < 6 || terms.length < 3) return null;
  try {
    const match = terms.map(t => '"' + t + '"').join(' OR ');
    const select = `
      SELECT v.book, v.chapter, v.verse, v.text
      FROM verse_search JOIN verses v ON v.rowid = verse_search.rowid
      WHERE verse_search MATCH ?
    `;
    const rows = db.prepare(select + ' ORDER BY bm25(verse_search) LIMIT 40').all(match);
    if (context?.book && context.chapter) {
      const book = context.book === 'Psalm' ? 'Psalms' : context.book;
      rows.push(...db.prepare(select + ' AND v.book = ? AND v.chapter = ? ORDER BY bm25(verse_search) LIMIT 20')
        .all(match, book, context.chapter));
    }
    const unique = new Map(rows.map(row => [`${row.book}:${row.chapter}:${row.verse}`, row]));
    const ranked = [...unique.values()].map(row => {
      const base = scoreQuote(text, row.text);
      const book = context?.book === 'Psalm' ? 'Psalms' : context?.book;
      const boost = base >= 0.72 && row.book === book
        ? (row.chapter === context.chapter ? 0.09 : 0.025) : 0;
      return { row, base, score: base + boost };
    }).filter(item => item.base >= 0.72)
      .sort((a, b) => b.score - a.score);
    const best = ranked[0];
    if (!best || best.score - (ranked[1]?.score || 0) < 0.06) return null;
    const { book, chapter, verse } = best.row;
    return {
      detected: { book, chapter, startVerse: verse, endVerse: verse, label: `${book} ${chapter}:${verse}` },
      verse: { reference: `${book} ${chapter}:${verse}`, verses: [best.row] },
      matchKind: 'quotation'
    };
  } catch (error) {
    console.warn('[Search] Quotation search unavailable:', error.message);
    return null;
  }
}

module.exports = { searchQuotation, scoreQuote };
