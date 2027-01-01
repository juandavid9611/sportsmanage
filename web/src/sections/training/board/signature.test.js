/* eslint-disable import/extensions */
import test from 'node:test';
import assert from 'node:assert/strict';

import { fitText, signedSize } from './signature.js';

test('the strips are added to the board, with the even sizes a video needs', () => {
  assert.deepEqual(signedSize(1280, 828.2), { width: 1280, height: 828 + 2 * 58, strip: 58 });
  const upright = signedSize(827, 1280);
  assert.ok([upright.width, upright.height, upright.strip].every((side) => side % 2 === 0));
});

test('a long name is cut to its place', () => {
  const measure = (text) => text.length;
  assert.equal(fitText('Club Demo', 9, measure), 'Club Demo');
  assert.equal(fitText('Club Deportivo Demo', 6, measure), 'Club…');
  assert.equal(fitText('Club', 0, measure), '');
});
