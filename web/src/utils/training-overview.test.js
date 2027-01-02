/* eslint-disable import/extensions */
import test from 'node:test';
import assert from 'node:assert/strict';

import { loadsOf, contentsOf, recordedOf, complianceOf, untouchedMoments } from './training-overview.js';

const exercise = (durationMinutes, content = null, moment = null) => ({ durationMinutes, content, moment });
const session = (day, exercises, extra = {}) => ({
  day,
  date: `${day}T18:00:00`,
  exercises,
  result: null,
  expectedRpe: null,
  ...extra,
});
const season = {
  stage: 'formation',
  moments: ['attack', 'defense', 'set_piece'],
  mesocycles: [
    { startDate: '2027-01-04', endDate: '2027-01-10', content: { tactical: 60, technical: 40 } },
    { startDate: '2027-01-11', endDate: '2027-01-17', content: { physical: 100 } },
  ],
};
const row = (sessions, seasons = [season]) => ({ sessions, seasons, weeks: [] });
const share = ({ items }, name) => {
  const item = items.find((one) => one.name === name);
  return [item.share, item.target];
};

test('submitted on time, late and missing', () => {
  const weeks = [
    { state: 'approved', late: false },
    { state: 'sent', late: true },
    { state: 'rejected', late: false },
    { state: 'missing', late: false },
    { state: 'not_due', late: false },
  ];
  assert.deepEqual(complianceOf([{ weeks }]), { onTime: 2, late: 1, missing: 1, total: 4, pending: 1 });
  assert.equal(complianceOf([]).total, 0);
});

test('only the sessions whose day came can be recorded', () => {
  const sessions = [
    session('2027-01-05', [], { result: { outcome: 'done' } }),
    session('2027-01-06', []),
    session('2027-01-20', []),
  ];
  assert.deepEqual(recordedOf([row(sessions)], '2027-01-10'), { total: 2, count: 1 });
});

test('the contents are compared with the mesocycle of each day', () => {
  const contents = contentsOf(
    row([
      session('2027-01-05', [exercise(30, 'tactical'), exercise(10, 'technical'), exercise(20)]),
      session('2027-01-12', [exercise(20, 'physical')]),
    ])
  );
  assert.deepEqual([contents.minutes, contents.tagged], [80, 60]);
  assert.deepEqual(share(contents, 'tactical'), [50, 45]); // 60 % of 60 minutes, out of 80
  assert.deepEqual(share(contents, 'technical'), [17, 30]);
  assert.deepEqual(share(contents, 'physical'), [33, 25]);
});

test('what was not trained does not count, and without data there is no percentage', () => {
  const off = session('2027-01-05', [exercise(30, 'tactical', 'attack')], { result: { outcome: 'not_done' } });
  const contents = contentsOf(row([off]));
  assert.deepEqual([contents.minutes, contents.tagged, ...share(contents, 'tactical')], [0, 0, null, null]);
  assert.deepEqual(share(contentsOf(row([session('2027-01-05', [exercise(30, 'tactical')])], [])), 'tactical'), [100, null]);
});

test('the moments of the season nobody worked on', () => {
  const worked = session('2027-01-05', [exercise(10, null, 'attack'), exercise(10)]);
  assert.deepEqual(untouchedMoments(row([worked])), ['defense', 'set_piece']);
  assert.equal(untouchedMoments(row([session('2027-01-05', [exercise(10)])])), null);
  assert.equal(untouchedMoments(row([worked], [])), null);
  const few = session('2027-01-06', [exercise(60)]);
  assert.equal(untouchedMoments(row([worked, few])), null); // 10 of 80 minutes say their moment
  assert.equal(contentsOf(row([session('2027-01-05', [exercise(10, 'tactical'), exercise(60)])])).enough, false);
});

test('the load of each week; the youngest work without loads', () => {
  const sessions = [
    session('2027-01-05', [exercise(60)], { expectedRpe: 5, result: { outcome: 'done', minutes: 50, rpe: 7 } }),
    session('2027-01-10', [exercise(40)], { expectedRpe: 3 }),
  ];
  assert.deepEqual(loadsOf(row(sessions), ['2027-01-04', '2027-01-11']), [
    { monday: '2027-01-04', planned: 420, real: 350 },
    { monday: '2027-01-11', planned: null, real: null },
  ]);
  assert.equal(loadsOf(row(sessions, [{ ...season, stage: 'initiation' }]), ['2027-01-04']), null);
});
