import test from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';
import { join, dirname, relative } from 'node:path';
import { readdirSync, readFileSync } from 'node:fs';

// Guard of plan participation-fold-in (D9, W1.3): the travel-template word for the people of an event is retired
// from web/src (file names, code, comments, locale keys and values). The people of an event are participations,
// attendance and call-ups. The word is built from two halves so this guard does not match itself.

const TERM = ['boo', 'ker'].join('');
const DETECT = new RegExp(TERM, 'i');
const TEXT = /\.(js|jsx|ts|tsx|json|css|md)$/;

const WEB = join(dirname(fileURLToPath(import.meta.url)), '..', '..');

function walk(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    return entry.isDirectory() ? walk(path) : [relative(WEB, path)];
  });
}

// Tracked files of web/src (git), or every file under it when git is not available.
function sourceFiles() {
  try {
    return execFileSync('git', ['ls-files', '--', 'src'], { cwd: WEB, encoding: 'utf8' })
      .split('\n')
      .filter(Boolean);
  } catch (error) {
    return walk(join(WEB, 'src'));
  }
}

test('the retired term is in no web/src file name', () => {
  assert.deepEqual(
    sourceFiles().filter((path) => DETECT.test(path)),
    []
  );
});

test('the retired term is in no web/src code, comment or locale file', () => {
  const leftovers = [];
  sourceFiles()
    .filter((path) => TEXT.test(path))
    .forEach((path) => {
      readFileSync(join(WEB, path), 'utf8')
        .split('\n')
        .forEach((line, index) => {
          if (DETECT.test(line)) leftovers.push(`${path}:${index + 1}: ${line.trim()}`);
        });
    });
  assert.deepEqual(leftovers, []);
});

test('the detection catches every casing', () => {
  [TERM, `${TERM}s`, TERM.toUpperCase(), `patch${TERM[0].toUpperCase()}${TERM.slice(1)}`].forEach(
    (word) => assert.equal(DETECT.test(word), true, word)
  );
  ['booking', 'participations', 'attendance'].forEach((word) =>
    assert.equal(DETECT.test(word), false, word)
  );
});
