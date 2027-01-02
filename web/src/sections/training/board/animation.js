/* eslint-disable import/extensions */
// How a sequence of steps moves. Pure functions. Times in seconds; places in percent of the pitch.
//
// Each step waits a moment and then moves to the next one during its own `duration`. A piece goes straight to its new
// place, unless the step has an arrow of it that ends there: then it follows the arrow, with its curve.
import { nearestToken } from './model.js';
import { PLAYER_TYPES } from './config.js';
import { clamp, round2, toViewBox } from './geometry.js';

export const HOLD_SECONDS = 0.45;
export const MOVE_SECONDS = 0.85;
export const DURATION_OPTIONS = [0.5, 1, 1.5, 2, 3, 5, 8];

// How far from a piece its arrow may start or end, in units of the board.
const PERSON_REACH = 24;
const BALL_REACH = 40;

const PERSON_ARROWS = ['run', 'press', 'dribble'];
const BALL_ARROWS = ['pass', 'air_pass', 'shot', 'dribble'];

export const MOVING_ARROWS = [...new Set([...PERSON_ARROWS, ...BALL_ARROWS])];

const isPerson = (token) => PLAYER_TYPES.includes(token.type);
const arrowsOf = (token) => {
  if (isPerson(token)) return PERSON_ARROWS;
  return token.type === 'ball' ? BALL_ARROWS : [];
};
const reachOf = (token) => (isPerson(token) ? PERSON_REACH : BALL_REACH);

const distance = (a, b, dims) => {
  const [from, to] = [toViewBox(a, dims), toViewBox(b, dims)];
  return Math.hypot(from.x - to.x, from.y - to.y);
};
const startOfArrow = (arrow) => ({ x: arrow.x1, y: arrow.y1 });
const endOfArrow = (arrow) => ({ x: arrow.x2, y: arrow.y2 });

// ----------------------------------------------------------------------

export const moveSeconds = (frame) => (frame.duration > 0 ? frame.duration : MOVE_SECONDS);

// When each step starts, and how long all of it takes.
export function timelineOf(frames) {
  let total = 0;
  const starts = frames.map((frame, index) => {
    const start = total;
    total += HOLD_SECONDS + (index < frames.length - 1 ? moveSeconds(frame) : 0);
    return start;
  });
  return { starts, total };
}

// Which step is on at `time`, and how much of its movement is done (0 to 1).
export function stepAt(frames, time) {
  const { starts } = timelineOf(frames);
  const index = Math.max(0, starts.findLastIndex((start) => start <= time));
  const moved = index < frames.length - 1 ? (time - starts[index] - HOLD_SECONDS) / moveSeconds(frames[index]) : 0;
  return { index, progress: clamp(moved, 0, 1) };
}

// ----------------------------------------------------------------------

// The way of a piece from `token` to `target`: { control, high }. Without control it is straight.
export function routeOf(token, target, arrows, dims) {
  const types = arrowsOf(token);
  const reach = reachOf(token);
  const arrow = arrows
    .filter((item) => types.includes(item.type))
    .map((item) => [item, distance(startOfArrow(item), token, dims), distance(endOfArrow(item), target, dims)])
    .filter(([, start, end]) => start <= reach && end <= reach)
    .sort((a, b) => a[1] + a[2] - b[1] - b[2])[0]?.[0];
  if (!arrow) return {};
  return {
    high: arrow.type === 'air_pass',
    // The piece may start next to the arrow: the curve goes along with it.
    ...(typeof arrow.cx === 'number' && {
      control: {
        x: arrow.cx + (token.x - arrow.x1 + target.x - arrow.x2) / 2,
        y: arrow.cy + (token.y - arrow.y1 + target.y - arrow.y2) / 2,
      },
    }),
  };
}

const mix = (a, b, t) => a + (b - a) * t;
// The short way around.
const mixAngle = (a, b, t) => a + ((((b - a) % 360) + 540) % 360 - 180) * t;
const along = (a, control, b, t) => (control !== undefined ? mix(mix(a, control, t), mix(control, b, t), t) : mix(a, b, t));
const ease = (t) => t * t * (3 - 2 * t);

const moved = (token, target) => token.x !== target.x || token.y !== target.y;

function tweenToken(token, target, arrows, t, dims) {
  const { control, high } = moved(token, target) ? routeOf(token, target, arrows, dims) : {};
  const scale = mix(token.scale || 1, target.scale || 1, t) * (high ? 1 + 0.6 * Math.sin(Math.PI * t) : 1);
  const turns = typeof token.facing === 'number' && typeof target.facing === 'number';
  return {
    ...token,
    x: along(token.x, control?.x, target.x, t),
    y: along(token.y, control?.y, target.y, t),
    scale,
    ...((token.rotation || target.rotation) && { rotation: mixAngle(token.rotation || 0, target.rotation || 0, t) }),
    ...(turns && { facing: mixAngle(token.facing, target.facing, t) }),
  };
}

const SIZES = ['x', 'y', 'w', 'h', 'r'];

function tweenZone(zone, target, t) {
  if (zone.points || target.points) return zone;
  const sizes = SIZES.filter((key) => typeof zone[key] === 'number' && typeof target[key] === 'number');
  return { ...zone, ...Object.fromEntries(sizes.map((key) => [key, mix(zone[key], target[key], t)])) };
}

// What is in both steps moves; the rest leaves at the beginning of the movement or arrives at its end.
function tweenLayer(from, to, t, tween, leaving = clamp(1 - t * 2, 0, 1)) {
  const targets = new Map(to.map((item) => [item.id, item]));
  const own = new Set(from.map((item) => item.id));
  const arriving = clamp(t * 2 - 1, 0, 1);
  return [
    ...from.map((item) => (targets.has(item.id) ? tween(item, targets.get(item.id)) : { ...item, fade: leaving })),
    ...to.filter((item) => !own.has(item.id)).map((item) => ({ ...item, fade: arriving })),
  ];
}

// The drawing at `time`. `fade` is the opacity of what comes or goes: it only exists while playing.
export function frameAt(frames, time, dims) {
  const { index, progress } = stepAt(frames, time);
  const from = frames[index];
  if (!progress) return from;
  const to = frames[index + 1];
  if (progress === 1) return to;
  const t = ease(progress);
  const same = (item) => item;
  const arrows = from.arrows || [];
  const layer = (key, tween) => tweenLayer(from[key] || [], to[key] || [], t, tween);
  return {
    tokens: layer('tokens', (token, target) => tweenToken(token, target, arrows, t, dims)),
    // An arrow stays while its piece goes over it.
    arrows: tweenLayer(arrows, to.arrows || [], t, same, clamp((1 - t) * 3, 0, 1)),
    zones: layer('zones', (zone, target) => tweenZone(zone, target, t)),
    drawings: layer('drawings', same),
  };
}

// ----------------------------------------------------------------------

// The next step of a drawing: each piece at the end of its arrow, and without the arrows already done. If no arrow
// belongs to a piece it is the same drawing.
export function stepAfter(frame, dims, id) {
  const targets = {};
  const done = [];
  const free = (check) => frame.tokens.filter((token) => check(token) && !targets[token.id]);
  const send = (token, arrow, end) => {
    if (!token) return;
    targets[token.id] = { x: round2(clamp(end.x, 0, 100)), y: round2(clamp(end.y, 0, 100)) };
    done.push(arrow.id);
  };

  frame.arrows.forEach((arrow) => {
    const start = startOfArrow(arrow);
    const end = endOfArrow(arrow);
    const carried = arrow.type === 'dribble';
    if (PERSON_ARROWS.includes(arrow.type)) {
      send(nearestToken(free(isPerson), start, dims, PERSON_REACH), arrow, end);
    }
    if (BALL_ARROWS.includes(arrow.type)) {
      const ball = nearestToken(free((token) => token.type === 'ball'), start, dims, BALL_REACH);
      // Carried, it stays on the same side of the player.
      send(ball, arrow, carried && ball ? { x: end.x + ball.x - start.x, y: end.y + ball.y - start.y } : end);
    }
  });

  const { duration, ...rest } = frame;
  return {
    ...rest,
    id,
    tokens: frame.tokens.map((token) => (targets[token.id] ? { ...token, ...targets[token.id] } : token)),
    arrows: frame.arrows.filter((arrow) => !done.includes(arrow.id)),
  };
}

// Where the pieces that moved were in the step before: [{ token, target, control }].
export const trailsOf = (before, tokens, dims) =>
  (before?.tokens || []).flatMap((token) => {
    const target = tokens.find((item) => item.id === token.id);
    if (!target || !moved(token, target)) return [];
    return [{ token, target, control: routeOf(token, target, before.arrows || [], dims).control }];
  });
