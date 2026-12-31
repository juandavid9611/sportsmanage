/* eslint-disable import/extensions */
import test from 'node:test';
import assert from 'node:assert/strict';

import { stepAt, frameAt, trailsOf, stepAfter, timelineOf, HOLD_SECONDS, MOVE_SECONDS } from './animation.js';

const DIMS = { width: 400, height: 400 };
const step = (id, layers = {}) => ({ id, tokens: [], arrows: [], zones: [], drawings: [], ...layers });
const player = (x, y, extra) => ({ id: 'p', type: 'player_own', x, y, ...extra });
const ball = (x, y) => ({ id: 'b', type: 'ball', x, y });
const arrow = (type, x1, y1, x2, y2, extra) => ({ id: type, type, x1, y1, x2, y2, ...extra });
const middle = (frames) => frameAt(frames, HOLD_SECONDS + MOVE_SECONDS / 2, DIMS);
const near = (a, b) => assert.ok(Math.abs(a - b) < 0.01, `${a} ≈ ${b}`);

test('each step lasts what it says, and an old one what it always lasted', () => {
  const { starts, total } = timelineOf([step('a'), { ...step('b'), duration: 3 }, step('c')]);
  near(starts[1], 1.3);
  near(starts[2], 1.3 + 3.45);
  near(total, 1.3 + 3.45 + 0.45);
  near(timelineOf([step('a')]).total, HOLD_SECONDS);
});

test('the moment falls in its step', () => {
  const frames = [step('a'), step('b')];
  assert.deepEqual(stepAt(frames, 0), { index: 0, progress: 0 });
  near(stepAt(frames, HOLD_SECONDS + MOVE_SECONDS / 2).progress, 0.5);
  assert.deepEqual(stepAt(frames, 99), { index: 1, progress: 0 });
});

test('a piece goes straight, and turns the short way', () => {
  const [token] = middle([
    step('a', { tokens: [player(10, 10, { facing: 350, rotation: 0 })] }),
    step('b', { tokens: [player(30, 50, { facing: 10, rotation: 0 })] }),
  ]).tokens;
  near(token.x, 20);
  near(token.y, 30);
  near(token.facing % 360, 0);
});

test('it follows the curve of its own arrow only', () => {
  const frames = (type) => [
    step('a', { tokens: [player(10, 50)], arrows: [arrow(type, 10, 50, 90, 50, { cx: 50, cy: 0 })] }),
    step('b', { tokens: [player(90, 50)] }),
  ];
  near(middle(frames('run')).tokens[0].y, 25);
  near(middle(frames('pass')).tokens[0].y, 50);
});

test('what comes or goes fades, and nothing of it is stored', () => {
  const frames = [step('a', { tokens: [player(10, 10)] }), step('b', { tokens: [ball(20, 20)] })];
  const early = frameAt(frames, HOLD_SECONDS + MOVE_SECONDS * 0.2, DIMS).tokens;
  assert.ok(early[0].fade > 0 && early[0].fade < 1);
  assert.equal(early[1].fade, 0);
  assert.equal(frameAt(frames, 0, DIMS), frames[0]);
  assert.equal(frameAt(frames, 99, DIMS), frames[1]);
});

test('the next step leaves each piece at the end of its arrow', () => {
  const link = arrow('link', 0, 0, 0, 0);
  const next = stepAfter(
    {
      ...step('a', {
        tokens: [player(10, 10), ball(12, 10), { id: 'q', type: 'player_own', x: 80, y: 80 }],
        arrows: [arrow('dribble', 10, 10, 40, 40), link],
      }),
      duration: 5,
    },
    DIMS,
    'n'
  );
  assert.deepEqual(next.tokens.map(({ x, y }) => [x, y]), [[40, 40], [42, 40], [80, 80]]);
  assert.deepEqual(next.arrows, [link]);
  assert.equal(next.id, 'n');
  assert.equal(next.duration, undefined);
});

test('a pass moves the ball and not who passes; without arrows it is the same drawing', () => {
  const from = step('a', { tokens: [player(10, 10), ball(13, 10)], arrows: [arrow('pass', 10, 10, 60, 10)] });
  assert.deepEqual(stepAfter(from, DIMS, 'n').tokens.map(({ x }) => x), [10, 60]);
  const still = step('a', { tokens: [player(10, 10)] });
  assert.deepEqual(stepAfter(still, DIMS, 'a'), still);
});

test('trails only for what moved', () => {
  const before = step('a', { tokens: [player(10, 10), ball(20, 20)] });
  assert.deepEqual(trailsOf(before, [player(10, 10), ball(30, 20)], DIMS).map(({ token }) => token.id), ['b']);
  assert.deepEqual(trailsOf(undefined, [player(10, 10)], DIMS), []);
});
