/* eslint-disable import/extensions */
import test from 'node:test';
import assert from 'node:assert/strict';

import { isDue, EFFORTS, monotony, realLoad, weekLoad, effortLevel, plannedLoad } from './training-load.js';

const session = (day, minutes, expectedRpe, result = null) => ({
  day,
  date: `${day}T17:00:00`,
  expectedRpe,
  result,
  exercises: [{ durationMinutes: minutes }],
});
const done = (minutes, rpe) => ({ outcome: 'done', minutes, rpe });
const week = (sessions, match = null) => ({
  sessions,
  days: ['11', '12', '13', '14', '15', '16', '17'].map((d) => ({
    date: `2027-01-${d}`,
    matchOffset: d === match ? 0 : null,
  })),
});

test('a load is minutes by effort, and unknown while one of them is missing', () => {
  assert.equal(plannedLoad(session('2027-01-12', 60, 7)), 420);
  assert.equal(plannedLoad(session('2027-01-12', 60, 0)), 0);
  assert.equal(plannedLoad(session('2027-01-12', 60, null)), null);
  assert.equal(plannedLoad(session('2027-01-12', 0, 7)), null);
  assert.equal(realLoad({ result: done(70, 8) }), 560);
  assert.equal(realLoad({ result: done(70, null) }), null);
  assert.equal(realLoad({ result: { outcome: 'not_done', minutes: 0, rpe: null } }), 0);
  assert.equal(realLoad({ result: null }), null);
});

test('each option is the centre of its part of the scale', () => {
  assert.deepEqual(EFFORTS.map(effortLevel), [0, 1, 2, 3, 4]);
  assert.deepEqual([0, 2, 6, 8, 10].map(effortLevel), [0, 1, 3, 4, 4]);
});

test('monotony cannot be computed when every day is the same', () => {
  assert.equal(monotony([300, 300, 300]), null);
  assert.equal(monotony([0, 0]), null);
  assert.equal(monotony([100]), null);
  assert.equal(monotony([2, 4, 6]), 2);
});

test('the week adds up its days, with rest as 0', () => {
  const load = weekLoad(week([session('2027-01-12', 60, 7, done(60, 7)), session('2027-01-14', 60, 7)]));
  assert.equal(load.planned.total, 840);
  // 420 on two of seven days: mean 120, sample deviation 204.9
  assert.equal(load.planned.monotony.toFixed(3), '0.586');
  assert.equal(load.planned.strain.toFixed(0), '492');
  // Half recorded: there is a total so far, and nothing else yet.
  assert.deepEqual([load.real.total, load.real.count, load.real.monotony, load.real.strain], [420, 1, null, null]);
  assert.deepEqual(load.days[1], { date: '2027-01-12', isMatch: false, planned: 420, real: 420 });
  assert.equal(load.days[0].planned, null);
});

test('two sessions in a day are added, and a match day is not a rest', () => {
  const sessions = [session('2027-01-12', 30, 4), session('2027-01-12', 60, 5)];
  const [alone, withMatch] = [weekLoad(week(sessions)), weekLoad(week(sessions, '17'))];
  assert.equal(alone.days[1].planned, 420);
  assert.ok(withMatch.planned.monotony > alone.planned.monotony);
});

test('a week without sessions or efforts has no load', () => {
  assert.deepEqual([weekLoad(week([])).planned.total, weekLoad(week([])).planned.complete], [null, false]);
  assert.equal(weekLoad(week([session('2027-01-12', 60, null)])).planned.total, null);
});

test('the result is for today or before', () => {
  assert.equal(isDue(session('2027-01-12', 60, 5), '2027-01-12'), true);
  assert.equal(isDue(session('2027-01-12', 60, 5), '2027-01-11'), false);
});
