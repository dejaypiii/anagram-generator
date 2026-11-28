/*
 * Anagramm-Suche und Sinn-Bewertung – JavaScript-Fassung von anagram.py.
 *
 * Läuft im Browser (Web Worker) und in Node (Tests). Die Wortlisten sind
 * bereits mit Hunspell geprüft (tools/export_wordlists.py), hier wird nur
 * noch gesucht und bewertet.
 */
(function (root) {
  "use strict";

  const UMLAUTS = { "ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss" };
  const ZIPF_FULL_SCORE = 6.0;
  const LETTER = /\p{L}/u;

  const RATINGS = {
    de: ["sehr sinnvoll", "sinnvoll", "möglich", "schwach"],
    en: ["very meaningful", "meaningful", "possible", "weak"],
  };

  function normalize(text, expandUmlauts) {
    let out = "";
    for (let c of text.toLowerCase()) {
      if (expandUmlauts && UMLAUTS[c]) c = UMLAUTS[c];
      for (const ch of c) if (LETTER.test(ch)) out += ch;
    }
    return out;
  }

  /** "Anzeigeform\tzipf[\tn]" je Zeile -> [{form, zipf, name}] */
  function parseLexicon(tsv) {
    const out = [];
    for (const line of tsv.split("\n")) {
      if (!line) continue;
      const [form, z, flag] = line.split("\t");
      out.push({ form, zipf: parseFloat(z), name: flag === "n" });
    }
    return out;
  }

  function rate(score, ui) {
    const labels = RATINGS[ui] || RATINGS.de;
    if (score >= 70) return labels[0];
    if (score >= 50) return labels[1];
    if (score >= 30) return labels[2];
    return labels[3];
  }

  /** Wie viel Sinn ergibt die Wortfolge? (0–100) – identisch zu anagram.py */
  function senseScore(words, zipfs) {
    const n = words.length;
    const mean = zipfs.reduce((a, b) => a + b, 0) / n;
    let base = 0.6 * mean + 0.4 * Math.min(...zipfs);
    base -= 0.8 * (n - 1);
    base -= 0.5 * words.filter((w) => [...w].length <= 2).length;
    const s = Math.max(0, Math.min(100, (base / ZIPF_FULL_SCORE) * 100));
    return Math.floor(s * 10 + 0.5) / 10; // wie anagram.py
  }

  function countLetters(s) {
    const m = new Map();
    for (const c of s) m.set(c, (m.get(c) || 0) + 1);
    return m;
  }

  function* permutations(arr) {
    if (arr.length <= 1) { yield arr.slice(); return; }
    for (let i = 0; i < arr.length; i++) {
      const rest = arr.slice(0, i).concat(arr.slice(i + 1));
      for (const p of permutations(rest)) yield [arr[i], ...p];
    }
  }

  function cmpText(a, b) { return a < b ? -1 : a > b ? 1 : 0; }
  function sortResults(list) {
    return list.sort((a, b) => b.score - a.score || a.words.length - b.words.length || cmpText(a.text, b.text));
  }

  /**
   * Sucht Anagramme.
   * @param {string} phrase
   * @param {Object<string, Array>} lexicons  Sprache -> parseLexicon(...)
   * @param {Object} opt  langs, maxWords, minZipf, minLen, expandUmlauts,
   *                      includeInput, exclude (Array), minScore, allowNames,
   *                      timeout (ms), ui
   * @returns {{results: Array, complete: boolean}}
   */
  function findAnagrams(phrase, lexicons, opt = {}) {
    const o = Object.assign({
      langs: ["de"], maxWords: 2, minZipf: 2.5, minLen: 2, expandUmlauts: false,
      includeInput: false, exclude: [], minScore: 0, allowNames: false, timeout: 20000, ui: "de",
    }, opt);

    if (o.langs.length > 1) {
      // Jede Sprache für sich: keine deutsch-englischen Mischsätze.
      const merged = new Map();
      let complete = true;
      for (const lg of o.langs) {
        const r = findAnagrams(phrase, lexicons, Object.assign({}, o, { langs: [lg], timeout: o.timeout / o.langs.length }));
        complete = complete && r.complete;
        for (const a of r.results) {
          const k = a.words.map((w) => w.toLowerCase()).sort().join(" ");
          const other = merged.get(k);
          if (!other) { merged.set(k, a); continue; }
          a.lang = other.lang = other.lang + "+" + lg;
          if (a.score > other.score) merged.set(k, a);
        }
      }
      return { results: sortResults([...merged.values()]), complete };
    }

    const lang = o.langs[0];
    const target = normalize(phrase, o.expandUmlauts);
    if (!target) return { results: [], complete: true };
    const targetLen = [...target].length;
    const exclude = new Set(o.exclude.map((w) => normalize(w, o.expandUmlauts)).filter(Boolean));
    const targetCount = countLetters(target);
    const letters = [...targetCount.keys()].sort();
    const targetVec = letters.map((c) => targetCount.get(c));

    // 1) Kandidaten: echte Wörter, deren Buchstaben in der Eingabe enthalten sind.
    const best = new Map(); // normalisiert -> {form, zipf}
    for (const e of lexicons[lang] || []) {
      if (e.zipf < o.minZipf) break; // Liste ist nach Häufigkeit sortiert
      if (e.name && !o.allowNames) continue;
      const key = normalize(e.form, o.expandUmlauts);
      const len = [...key].length;
      if (len < o.minLen || len > targetLen || exclude.has(key)) continue;
      const prev = best.get(key);
      if (prev && prev.zipf >= e.zipf) continue;
      const c = countLetters(key);
      let fits = true;
      for (const [ch, n] of c) if (n > (targetCount.get(ch) || 0)) { fits = false; break; }
      if (fits) best.set(key, { form: e.form, zipf: e.zipf });
    }

    const cands = [...best.entries()].map(([key, v]) => ({ key, len: [...key].length, form: v.form, zipf: v.zipf }));
    cands.sort((a, b) => b.len - a.len || b.zipf - a.zipf || cmpText(a.key, b.key));
    for (const c of cands) {
      const m = countLetters(c.key);
      c.vec = letters.map((l) => m.get(l) || 0);
    }
    const bySig = new Map();
    cands.forEach((c, i) => {
      const sig = [...c.key].sort().join("");
      if (!bySig.has(sig)) bySig.set(sig, []);
      bySig.get(sig).push(i);
    });

    const inputWords = phrase.split(/\s+/).map((w) => normalize(w, o.expandUmlauts)).filter(Boolean).sort();
    const inputSorted = inputWords.join(" ");
    const inputJoined = inputWords.join("");
    const results = [];
    const deadline = Date.now() + o.timeout;
    let complete = true;
    let steps = 0;

    function isTrivial(keys) {
      if (keys.slice().sort().join(" ") === inputSorted) return true;
      for (const p of permutations(keys)) {
        const j = p.join("");
        if (j === target || j === inputJoined) return true;
      }
      return false;
    }

    function emit(indices) {
      const keys = indices.map((i) => cands[i].key);
      if (!o.includeInput && isTrivial(keys)) return;
      const words = indices.map((i) => cands[i].form);
      const zipfs = indices.map((i) => cands[i].zipf);
      const s = senseScore(words, zipfs);
      if (s >= o.minScore) {
        results.push({ text: words.join(" "), words, score: s, rating: rate(s, o.ui), zipf: zipfs, lang });
      }
    }

    function signature(vec) {
      let s = "";
      for (let i = 0; i < letters.length; i++) s += letters[i].repeat(vec[i]);
      return s;
    }

    // 2) Rekursive Suche; Indizes nicht-fallend => keine Permutations-Duplikate.
    function search(start, remaining, left, chosen) {
      if (!complete) return;
      if ((++steps & 1023) === 0 && Date.now() > deadline) { complete = false; return; }
      for (const i of bySig.get(signature(remaining)) || []) if (i >= start) emit(chosen.concat(i));
      if (chosen.length + 1 >= o.maxWords) return;
      for (let i = start; i < cands.length; i++) {
        const c = cands[i];
        if (c.len >= left || left - c.len < o.minLen) continue;
        let ok = true;
        for (let k = 0; k < remaining.length; k++) if (c.vec[k] > remaining[k]) { ok = false; break; }
        if (!ok) continue;
        search(i, remaining.map((r, k) => r - c.vec[k]), left - c.len, chosen.concat(i));
        if (!complete) return;
      }
    }

    search(0, targetVec, targetLen, []);
    return { results: sortResults(results), complete };
  }

  const api = { normalize, parseLexicon, senseScore, rate, findAnagrams };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Anagram = api;
})(typeof self !== "undefined" ? self : this);
