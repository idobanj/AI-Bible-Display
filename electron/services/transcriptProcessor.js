const { parseBibleReference, resetActiveContext, getActiveContext } = require('./referenceParser');
const { searchQuotation } = require('./quotationSearch');
const { findVerse } = require('../database/bibleQueries');

function createTranscriptProcessor(db) {
  let recent = '';
  let timer = null;
  function reset() {
    clearTimeout(timer);
    recent = '';
    resetActiveContext();
  }
  function process(text) {
    if (typeof text !== 'string' || !text.trim()) {
      return { transcript: '', detected: null, verse: null };
    }
    const trimmed = text.trim();
    const prefix = recent ? recent + ' ' : '';
    const combined = prefix + trimmed;
    const validate = ref => !!findVerse(db, ref);
    let reference = parseBibleReference(combined, null, { minEnd: prefix.length, validate });
    if (!reference) reference = parseBibleReference(trimmed, null, { validate });
    const context = getActiveContext();
    const quotation = !reference ? searchQuotation(db, trimmed, context) : null;
    const splitQuotation = !reference && !quotation && prefix && trimmed.split(/\s+/).length >= 2
      ? searchQuotation(db, combined, context) : null;
    recent = combined.split(/\s+/).slice(-40).join(' ');
    clearTimeout(timer);
    timer = setTimeout(() => { recent = ''; }, 5000);
    timer.unref?.();
    return reference
      ? { transcript: text, detected: reference, verse: findVerse(db, reference), matchKind: 'reference' }
      : { transcript: text, ...(quotation || splitQuotation || { detected: null, verse: null }) };
  }
  return { process, reset };
}

module.exports = { createTranscriptProcessor };
