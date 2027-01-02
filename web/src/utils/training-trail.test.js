/* eslint-disable import/extensions */
import test from 'node:test';
import assert from 'node:assert/strict';

import { trailTo, trailBack } from './training-trail.js';

const inbox = { name: 'Inbox', href: '/inbox' };
const week = { name: 'Week', href: '/week?date=2026-12-28&id=w1' };
const session = { name: 'Session', href: '/s1' };

test('each page adds itself to the trail', () => {
  assert.deepEqual(trailTo([], inbox, '/week?id=w1'), [inbox]);
  assert.deepEqual(trailTo([inbox], week, '/s1'), [inbox, week]);
});

test('going on to a page already walked through cuts the trail there', () => {
  assert.deepEqual(trailTo([inbox, week], session, '/week?id=w1'), [inbox]);
  assert.deepEqual(trailTo([week], session, '/week'), []);
});

test('going back keeps the earlier pages, and says when the page was not on the way', () => {
  assert.deepEqual(trailBack([inbox, week], '/week?id=w1'), [inbox]);
  assert.equal(trailBack([inbox], '/week?id=w1'), null);
});
