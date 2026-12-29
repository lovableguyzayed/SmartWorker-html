// A trial key, made the way the owner's is: by the page's own code (tools/apk-ki-key.html).
//     node tests/page_key.mjs > a.key
import { readFileSync } from 'node:fs';

const page = readFileSync(new URL('../tools/apk-ki-key.html', import.meta.url), 'utf8');
const from = page.indexOf('/* The key is made here'), to = page.indexOf('/* The same reading as');
if (from < 0 || to < from) throw new Error('The part of the page that makes the key is not where it was.');
const makeKey = new Function(page.slice(from, to) + '; return makeKey;')();
const key = await makeKey();
console.log(key.text);
console.error(key.code);
