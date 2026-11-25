import test from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';
import { join, dirname, relative } from 'node:path';
import { readdirSync, readFileSync } from 'node:fs';

// Guard of plan remove-tour-term (section 4): the retired term "tour" may not come back in web/src. The club event is
// `clubEvent` / `ClubEvent` / `club-event`. Same detection as the plan (case-insensitive, not `tournament`, not
// `walktour`, not the `photoUrl` false positive), the same guided-tour stoplist (D9: that feature keeps its names)
// and the allowlist of the release.

const DETECT = /(?<!walk)(?<!pho)tour(?!nament)/i;
// The guided-tour onboarding (walktour feature, stored User.tour_preferences): lines that match are skipped.
const STOP =
  /[Tt]our_?[Pp]references|tour-preferences|tourPrefs|[Ss]een(Invoice)?Tour|mark_tour_seen|tour_key|tourKey|tour_invoice_|tour-seen|[Tt]ourHelpers|handleTourCallback|markTourSeen/;
// Files that may still hold the term: the legacy redirects (until R4), the walktour library, this guard.
const ALLOW_FILES = new Set(['src/routes/legacy-paths.js', 'src/utils/no-tour-term.test.js']);
const ALLOW_DIRS = ['src/components/walktour/'];
const TEXT = /\.(js|jsx|ts|tsx|json|css|md)$/;

const WEB = join(dirname(fileURLToPath(import.meta.url)), '..', '..');

const allowed = (path) => ALLOW_FILES.has(path) || ALLOW_DIRS.some((dir) => path.startsWith(dir));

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

test('no "tour" left in web/src file names', () => {
  const names = sourceFiles().filter((path) => !allowed(path) && DETECT.test(path));
  assert.deepEqual(names, []);
});

test('no "tour" left in web/src code, comments or locale files (guided-tour family excepted)', () => {
  const leftovers = [];
  sourceFiles()
    .filter((path) => TEXT.test(path) && !allowed(path))
    .forEach((path) => {
      readFileSync(join(WEB, path), 'utf8')
        .split('\n')
        .forEach((line, index) => {
          if (DETECT.test(line) && !STOP.test(line))
            leftovers.push(`${path}:${index + 1}: ${line.trim()}`);
        });
    });
  assert.deepEqual(leftovers, []);
});

test('the detection ignores the false friends and catches the term', () => {
  ['tournament', 'Tournaments', 'walktour', 'useWalktour', 'photoUrl', 'photoURL'].forEach((word) =>
    assert.equal(DETECT.test(word), false, word)
  );
  ['tour', 'Tours', 'TOUR_X', 'tour-list', 'my_tour', 'sections/tour/x.jsx'].forEach((word) =>
    assert.equal(DETECT.test(word), true, word)
  );
  [
    'markTourSeen(id)',
    'useGetTourPreferences',
    "t('tour_invoice_step1_title')",
    'hasSeenInvoiceTour',
  ].forEach((line) => assert.equal(STOP.test(line), true, line));
});
