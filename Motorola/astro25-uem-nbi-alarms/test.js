// Replays captured NBI traps through the three preprocessing scripts with the template's
// default macro values substituted the way the Zabbix server does it (verbatim).
const fs = require('fs');
const traps = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const macros = JSON.parse(fs.readFileSync('macros.json', 'utf8'));
function substitute(src) {
  for (const [k, v] of Object.entries(macros)) src = src.split(k).join(v);
  if (/\{\$[A-Z0-9._]+\}/.test(src)) throw new Error('unresolved macro in script');
  return src;
}
function run(src, value) { try { return new Function('value', src)(value); } catch (e) { return 'DISCARD: ' + e; } }
const site = fs.readFileSync('site.js', 'utf8') + '\n';
const scripts = {
  ALARM: substitute(site + fs.readFileSync('alarm-stream.js', 'utf8')),
  PROMO: substitute(site + fs.readFileSync('promoted-stream.js', 'utf8')),
  FEED: substitute(fs.readFileSync('decoded-feed.js', 'utf8')),
};
// Same expressions the template uses in trigger tags / event name.
const tagRe = {
  severity: /^[^|]*\|([^|]*)\|/,
  category: /^[^|]*\|[^|]*\|([^|]*)\|/,
  entity:   /^[^|]*\|[^|]*\|[^|]*\|([^|]*)\|/,
  eventid:  /^[^|]*\|[^|]*\|[^|]*\|[^|]*\|([^|]*)\|/,
  device:   /^[^|]*\|[^|]*\|[^|]*\|[^|]*\|[^|]*\|([^|]*)\|/,
  site:     /^[^|]*\|[^|]*\|[^|]*\|[^|]*\|[^|]*\|[^|]*\|[^|]*\|[^|]*\|([^|]*)/,
  name:     /^[^|]*\|[^|]*\|[^|]*\|[^|]*\|[^|]*\|([^|]*)\|([^|]*)\|([^|]{0,160})/,
};
const counts = { ALARM: 0, PROMO: 0, FEED: 0 };
for (const t of traps) {
  for (const [name, src] of Object.entries(scripts)) {
    const out = run(src, t);
    if (out.startsWith('DISCARD')) continue;
    counts[name]++;
    console.log(name.padEnd(5), ':', out);
    if (name !== 'FEED') for (const k in tagRe) { const m = tagRe[k].exec(out); console.log('      ', k.padEnd(8), '=', k === 'name' ? `${m[1]}|${m[2]}|${m[3]}` : (m && m[1])); }
  }
  console.log('---');
}
console.log(JSON.stringify(counts), 'of', traps.length);
