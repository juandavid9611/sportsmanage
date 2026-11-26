import test from 'node:test';
import { join } from 'node:path';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { readdirSync, readFileSync } from 'node:fs';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { paths } from '../../routes/paths.js';
import { INSIGHT_LOCALE_KEYS } from './insight-cards.js';
import { buildClubAreaNav, AREA_NAV_ICON_KEYS } from '../../layouts/nav-areas.js';
/* eslint-enable import/extensions */

// Every translation key of the area nav, the insight cards and the area pages exists in es AND en.

const SRC = join(fileURLToPath(new URL('.', import.meta.url)), '..', '..');
const readJson = (lang) =>
  JSON.parse(readFileSync(join(SRC, 'locales', 'langs', lang, 'common.json'), 'utf8'));

const sourceFiles = (dir) =>
  readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return sourceFiles(path);
    return /\.(js|jsx)$/.test(entry.name) && !entry.name.endsWith('.test.js') ? [path] : [];
  });

// Nav keys: run the real area tree with an identity `t` and collect every subheader and title
// (the version subheader is a literal, not a key).
const navKeys = () => {
  const icons = Object.fromEntries(AREA_NAV_ICON_KEYS.map((key) => [key, key]));
  const groups = buildClubAreaNav({ t: (key) => key, paths, icons });
  const titles = (items) => items.flatMap((item) => [item.title, ...titles(item.children || [])]);
  return groups
    .flatMap((group) => [group.subheader, ...titles(group.items)])
    .filter((key) => !key.startsWith('SportsManage '));
};

// Literal keys of `t('...')` calls in the area pages and their components.
const literalKeys = () =>
  [join(SRC, 'sections', 'areas'), join(SRC, 'pages', 'dashboard', 'areas')]
    .flatMap(sourceFiles)
    .flatMap((file) =>
      [...readFileSync(file, 'utf8').matchAll(/\bt\(\s*'([^']+)'/g)].map((match) => match[1])
    );

test('every key used by the area nav, the cards and the area pages exists in es and en', () => {
  const keys = [...new Set([...navKeys(), ...INSIGHT_LOCALE_KEYS, ...literalKeys()])];
  assert.ok(keys.length > 50, `only ${keys.length} keys found: the scan is broken`);
  ['es', 'en'].forEach((lang) => {
    const messages = readJson(lang);
    const missing = keys.filter((key) => typeof messages[key] !== 'string' || !messages[key].trim());
    assert.deepEqual(missing, [], `missing in ${lang}: ${missing.join(', ')}`);
  });
});

test('the nav scan finds the area keys', () => {
  const keys = navKeys();
  ['nav_area_sports', 'nav_training', 'nav_attendance', 'label_finanzas_summary', 'nav_more'].forEach(
    (key) => assert.ok(keys.includes(key), key)
  );
});

test('the page scan finds the literal keys (guards the regex)', () => {
  const keys = literalKeys();
  ['nav_area_sports', 'label_all_matches', 'insight_preview_banner', 'label_last_n_days'].forEach(
    (key) => assert.ok(keys.includes(key), key)
  );
});
