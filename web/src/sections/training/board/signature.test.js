/* eslint-disable import/extensions */
import test from 'node:test';
import assert from 'node:assert/strict';

import { inkOn, fitText } from './signature.js';

test('a long name is cut to its place', () => {
  const measure = (text) => text.length;
  assert.equal(fitText('Club Demo', 9, measure), 'Club Demo');
  assert.equal(fitText('Club Deportivo Demo', 6, measure), 'Club…');
  assert.equal(fitText('Club', 0, measure), '');
});

test('the white of the logo is seen through and the rest takes the ink', () => {
  const pixels = [255, 255, 255, 255, 0, 75, 190, 255];
  assert.deepEqual(inkOn(pixels, 30), [30, 30, 30, 0, 30, 30, 30, 255]);
});
