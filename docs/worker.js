/* Web Worker: lädt die Wortlisten und sucht, ohne die Seite zu blockieren. */
importScripts("anagram.js");

const lexicons = {};
const loading = {};

function load(lang) {
  if (!loading[lang]) {
    loading[lang] = fetch(`data/${lang}.tsv`)
      .then((r) => {
        if (!r.ok) throw new Error(`Wortliste ${lang} nicht gefunden (${r.status})`);
        return r.text();
      })
      .then((t) => { lexicons[lang] = Anagram.parseLexicon(t); });
  }
  return loading[lang];
}

self.onmessage = async (ev) => {
  const { id, phrase, options } = ev.data;
  try {
    await Promise.all(options.langs.map(load));
    const t0 = performance.now();
    const { results, complete } = Anagram.findAnagrams(phrase, lexicons, options);
    self.postMessage({ id, results, complete, ms: Math.round(performance.now() - t0) });
  } catch (err) {
    self.postMessage({ id, error: String(err.message || err) });
  }
};
