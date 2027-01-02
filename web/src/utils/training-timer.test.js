/* eslint-disable import/extensions */
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  planOf,
  phaseAt,
  totalOf,
  withSets,
  withTime,
  clockText,
  skipPhase,
  NEW_TIMER,
  secondsOf,
  pauseTimer,
  startTimer,
  timedMinutes,
} from './training-timer.js';

const plan = { sets: 3, work: 240, rest: 60 };

test('an exercise starts as one series with its planned minutes', () => {
  assert.deepEqual(planOf({ durationMinutes: 20 }), { sets: 1, work: 1200, rest: 0 });
  assert.equal(planOf({ durationMinutes: '' }).work, 600);
});

test('work, rest and the end, without a rest after the last series', () => {
  assert.equal(totalOf(plan), 840);
  assert.deepEqual(phaseAt(plan, 0), { kind: 'work', set: 1, left: 240, length: 240 });
  assert.deepEqual(phaseAt(plan, 250), { kind: 'rest', set: 1, left: 50, length: 60 });
  assert.deepEqual(phaseAt(plan, 300), { kind: 'work', set: 2, left: 240, length: 240 });
  assert.equal(phaseAt(plan, 839).kind, 'work');
  assert.equal(phaseAt(plan, 840).kind, 'done');
  assert.equal(phaseAt({ sets: 2, work: 60, rest: 0 }, 60).set, 2);
});

test('dividing in series shares the time, unless the length was chosen by hand', () => {
  const four = withSets({ sets: 1, work: 1200, rest: 0 }, 4);
  assert.deepEqual(four, { sets: 4, work: 255, rest: 60 });
  assert.equal(totalOf(four), 1200);
  assert.deepEqual(withSets(four, 1), { sets: 1, work: 1200, rest: 0 });
  assert.equal(withSets({ ...plan, fixed: true }, 5).work, 240);
  assert.equal(withSets(plan, 0).sets, 1);
});

test('times go up and back down by the same steps, inside the limits', () => {
  assert.equal(withTime(plan, 'work', 1).work, 270);
  assert.equal(withTime({ ...plan, work: 180 }, 'work', -1).work, 165);
  assert.equal(withTime({ ...plan, work: 165 }, 'work', 1).work, 180);
  assert.equal(withTime({ ...plan, work: 5 }, 'work', -1).work, 5);
  assert.equal(withTime({ ...plan, rest: 0 }, 'rest', -1).rest, 0);
});

test('the clock follows the hour, pauses and never goes past the end', () => {
  const running = startTimer(NEW_TIMER, 1000);
  assert.equal(secondsOf(running, plan, 91000), 90);
  const paused = pauseTimer(running, plan, 91000);
  assert.equal(secondsOf(paused, plan, 999000), 90);
  assert.equal(secondsOf(running, plan, 9e9), 840);
});

test('what is skipped is not trained time', () => {
  const skipped = skipPhase(startTimer(NEW_TIMER, 1000), plan, 61000);
  assert.deepEqual(skipped, { elapsed: 240, skipped: 180, startedAt: 61000 });
  assert.equal(phaseAt(plan, secondsOf(skipped, plan, 61000)).kind, 'rest');
  assert.equal(timedMinutes([{ timer: pauseTimer(skipped, plan, 121000), plan }], 0), 2);
});

test('minutes are only known when every exercise used the clock', () => {
  const done = { timer: { elapsed: 840, skipped: 0, startedAt: null }, plan };
  assert.equal(timedMinutes([done, done], 0), 28);
  assert.equal(timedMinutes([done, { timer: undefined, plan }], 0), null);
  assert.equal(timedMinutes([], 0), null);
});

test('clock text', () => {
  assert.equal(clockText(0), '0:00');
  assert.equal(clockText(59.2), '1:00');
  assert.equal(clockText(615), '10:15');
});
