/* eslint-disable import/extensions */
// What can be done to a drawing. Pure functions: they take its layers ({ tokens, arrows, zones, drawings }) and answer
// only the layers that change, or null when there is nothing to do. New ids come from `newId`.
import { formationSlots } from './formations.js';
import { PLAYER_TYPES, DEFAULT_ZONE_COLOR, DEFAULT_MARKER_COLOR, POLYGON_CLOSE_THRESHOLD } from './config.js';
import { clamp, round2, toViewBox, controlThrough, tokenFootprint, MAX_TOKEN_SCALE, MIN_TOKEN_SCALE } from './geometry.js';

export const LAYERS = ['tokens', 'arrows', 'zones', 'drawings'];

const COPY_OFFSET = 4;

export const DEFAULT_ZONE_LOOK = { color: DEFAULT_ZONE_COLOR, style: 'solid' };

export const layersOf = (diagram) => Object.fromEntries(LAYERS.map((key) => [key, diagram?.[key] || []]));

export const isEmpty = (layers) => LAYERS.every((key) => !layers[key].length);

const layerWith = (layers, id) => LAYERS.find((key) => layers[key].some((item) => item.id === id));

const updateIn = (layers, key, id, change) => ({
  [key]: layers[key].map((item) => (item.id === id ? { ...item, ...change(item) } : item)),
});

// ----------------------------------------------------------------------

function defaultLabel(type, tokens) {
  if (type === 'goalkeeper') return 'GK';
  if (type === 'joker') return 'C';
  if (type === 'referee') return 'A';
  if (PLAYER_TYPES.includes(type)) {
    return String(tokens.filter((token) => token.type === type).length + 1);
  }
  return '';
}

export function createToken(layers, type, point, id) {
  return {
    id,
    type,
    x: point.x,
    y: point.y,
    label: defaultLabel(type, layers.tokens),
    ...(type === 'marker' && { color: DEFAULT_MARKER_COLOR }),
  };
}

// `start` and `end` may come from a token: a link remembers which.
export const createArrow = (type, start, end, id) => ({
  id,
  type,
  x1: start.x,
  y1: start.y,
  x2: end.x,
  y2: end.y,
  ...(type === 'link' && { from: start.tokenId, to: end.tokenId }),
});

// The zone dragged from one point to another.
export function createZone(subtype, start, end, id, look = DEFAULT_ZONE_LOOK) {
  if (subtype === 'rect') {
    return {
      id,
      type: 'zone_rect',
      x: Math.min(start.x, end.x),
      y: Math.min(start.y, end.y),
      w: Math.max(Math.abs(end.x - start.x), 3),
      h: Math.max(Math.abs(end.y - start.y), 3),
      ...look,
    };
  }
  const r = Math.max(Math.hypot(end.x - start.x, end.y - start.y), 3);
  return { id, type: 'zone_circle', x: start.x, y: start.y, r, ...look };
}

export const createPolygon = (points, id, look = DEFAULT_ZONE_LOOK) => ({
  id,
  type: 'zone_polygon',
  points,
  x: points[0].x,
  y: points[0].y,
  ...look,
});

// Clicking back near the first vertex closes the shape, once it is at least a triangle.
export const closesPolygon = (points, point) =>
  points.length >= 3 && Math.hypot(point.x - points[0].x, point.y - points[0].y) <= POLYGON_CLOSE_THRESHOLD;

// ----------------------------------------------------------------------

export const updateToken = (layers, id, change) => updateIn(layers, 'tokens', id, () => change);
export const updateZone = (layers, id, change) => updateIn(layers, 'zones', id, () => change);

// Each point of an element: what has to stay inside the pitch when it moves.
function pointsOf(item) {
  if ('x1' in item) return [{ x: item.x1, y: item.y1 }, { x: item.x2, y: item.y2 }];
  if (item.points) return item.points;
  return [{ x: item.x, y: item.y }];
}

const elementsOf = (layers, ids) => LAYERS.flatMap((key) => layers[key].filter((item) => ids.includes(item.id)));

// A link has no place of its own: it goes wherever its two people are.
const movable = (layers, ids) => elementsOf(layers, ids).filter((item) => item.type !== 'link');

const mapAll = (layers, change) => Object.fromEntries(LAYERS.map((key) => [key, layers[key].map(change)]));

function displaced(item, dx, dy) {
  const x = (value) => round2(value + dx);
  const y = (value) => round2(value + dy);
  return {
    ...item,
    ...('x' in item && { x: x(item.x), y: y(item.y) }),
    ...('x1' in item && { x1: x(item.x1), y1: y(item.y1), x2: x(item.x2), y2: y(item.y2) }),
    ...('cx' in item && { cx: x(item.cx), cy: y(item.cy) }),
    // the shape of a polygon or a stroke lives in its points
    ...(item.points && { points: item.points.map((p) => ({ ...p, x: x(p.x), y: y(p.y) })) }),
  };
}

export const snapTo = (value, step) => (step ? round2(Math.round(value / step) * step) : value);

// Moves elements together, stopping at the edge without deforming them. `original`: the layers when the drag started.
// With `grid` ({ x, y } in percent) the first one lands on it.
export function shiftElements(original, ids, dx, dy, grid) {
  const points = movable(original, ids).flatMap(pointsOf);
  if (!points.length) return null;
  const limit = (delta, axis) => {
    const values = points.map((p) => p[axis]);
    const wanted = grid ? snapTo(values[0] + delta, grid[axis]) - values[0] : delta;
    return clamp(wanted, Math.min(0, -Math.min(...values)), Math.max(0, 100 - Math.max(...values)));
  };
  const [moveX, moveY] = [limit(dx, 'x'), limit(dy, 'y')];
  return mapAll(original, (item) => (ids.includes(item.id) ? displaced(item, moveX, moveY) : item));
}

// ----------------------------------------------------------------------

// The arrows as they are drawn: a link follows the two people it joins.
export function resolveLinks({ arrows, tokens }) {
  return arrows.map((arrow) => {
    if (arrow.type !== 'link') return arrow;
    const from = tokens.find((token) => token.id === arrow.from);
    const to = tokens.find((token) => token.id === arrow.to);
    return { ...arrow, ...(from && { x1: from.x, y1: from.y }), ...(to && { x2: to.x, y2: to.y }) };
  });
}

export const updateArrow = (layers, id, change) => updateIn(layers, 'arrows', id, () => change);

// Drags one end of an arrow, or its middle to curve it.
export function reshapeArrow(layers, id, handle, point) {
  const arrow = layers.arrows.find((item) => item.id === id);
  if (!arrow) return null;
  if (handle === 'start') return updateArrow(layers, id, { x1: point.x, y1: point.y });
  if (handle === 'end') return updateArrow(layers, id, { x2: point.x, y2: point.y });
  return updateArrow(layers, id, controlThrough(arrow, point));
}

export const straighten = (layers, id) => ({
  arrows: layers.arrows.map((arrow) => {
    if (arrow.id !== id) return arrow;
    const { cx, cy, ...rest } = arrow;
    return rest;
  }),
});

// ----------------------------------------------------------------------

export const patchElements = (layers, ids, change) =>
  mapAll(layers, (item) => (ids.includes(item.id) ? { ...item, ...change } : item));

// Choosing one of a group chooses all of it. What is locked stays out.
export function withGroups(layers, ids) {
  const groups = elementsOf(layers, ids)
    .map((item) => item.groupId)
    .filter(Boolean);
  return LAYERS.flatMap((key) => layers[key])
    .filter((item) => !item.locked && (ids.includes(item.id) || groups.includes(item.groupId)))
    .map((item) => item.id);
}

export const countLocked = (layers) => LAYERS.flatMap((key) => layers[key]).filter((item) => item.locked).length;

export const unlockAll = (layers) => mapAll(layers, (item) => (item.locked ? { ...item, locked: false } : item));

// ----------------------------------------------------------------------

function boundsOf(item) {
  if (item.type === 'zone_rect') return { x: [item.x, item.x + item.w], y: [item.y, item.y + item.h] };
  const points = pointsOf(item);
  const range = (axis) => {
    const values = points.map((p) => p[axis]);
    return [Math.min(...values), Math.max(...values)];
  };
  return { x: range('x'), y: range('y') };
}

// Which part of an element lines up: 0 its start, 0.5 its middle, 1 its end.
const EDGES = {
  left: ['x', 0],
  center: ['x', 0.5],
  right: ['x', 1],
  top: ['y', 0],
  middle: ['y', 0.5],
  bottom: ['y', 1],
};
const partOf = ([from, to], part) => from + (to - from) * part;

// `moves`: { id: how far along the axis }.
const moveEach = (layers, axis, moves) =>
  mapAll(layers, (item) =>
    item.id in moves ? displaced(item, axis === 'x' ? moves[item.id] : 0, axis === 'y' ? moves[item.id] : 0) : item
  );

export function alignElements(layers, ids, edge) {
  const [axis, part] = EDGES[edge];
  const items = movable(layers, ids).map((item) => ({ id: item.id, range: boundsOf(item)[axis] }));
  if (items.length < 2) return null;
  const ends = items.flatMap((item) => item.range);
  const target = partOf([Math.min(...ends), Math.max(...ends)], part);
  return moveEach(layers, axis, Object.fromEntries(items.map(({ id, range }) => [id, target - partOf(range, part)])));
}

// The same distance between their middles; the first and the last stay where they are.
export function distributeElements(layers, ids, axis) {
  const items = movable(layers, ids)
    .map((item) => ({ id: item.id, at: partOf(boundsOf(item)[axis], 0.5) }))
    .sort((a, b) => a.at - b.at);
  if (items.length < 3) return null;
  const step = (items[items.length - 1].at - items[0].at) / (items.length - 1);
  return moveEach(layers, axis, Object.fromEntries(items.map(({ id, at }, i) => [id, items[0].at + step * i - at])));
}

// ----------------------------------------------------------------------

export function resizeZone(layers, id, point) {
  const zone = layers.zones.find((item) => item.id === id);
  if (!zone || zone.type === 'zone_polygon') return null;
  if (zone.type === 'zone_rect') {
    return updateZone(layers, id, {
      w: round2(clamp(point.x - zone.x, 3, 100)),
      h: round2(clamp(point.y - zone.y, 3, 100)),
    });
  }
  return updateZone(layers, id, { r: round2(clamp(Math.hypot(point.x - zone.x, point.y - zone.y), 3, 60)) });
}

export function resizeToken(layers, id, point, dims) {
  const token = layers.tokens.find((item) => item.id === id);
  if (!token) return null;
  const center = toViewBox(token, dims);
  const target = toViewBox(point, dims);
  const distance = Math.hypot(target.x - center.x, target.y - center.y);
  const scale = distance / (tokenFootprint(token.type) * Math.SQRT1_2);
  return updateToken(layers, id, { scale: round2(clamp(scale, MIN_TOKEN_SCALE, MAX_TOKEN_SCALE)) });
}

export function rotateToken(layers, id, point, dims) {
  const token = layers.tokens.find((item) => item.id === id);
  if (!token) return null;
  const center = toViewBox(token, dims);
  const target = toViewBox(point, dims);
  const angle = (Math.atan2(target.y - center.y, target.x - center.x) * 180) / Math.PI;
  const degrees = round2((((angle + 90) % 360) + 360) % 360);
  // A person looks somewhere, with the number always upright; material turns whole.
  const isPlayer = PLAYER_TYPES.includes(token.type);
  return updateToken(layers, id, isPlayer ? { facing: degrees, rotation: 0 } : { rotation: degrees });
}

// ----------------------------------------------------------------------

// A link disappears with any of the people it joins.
export function removeElements(layers, ids) {
  const left = Object.fromEntries(LAYERS.map((key) => [key, layers[key].filter((item) => !ids.includes(item.id))]));
  return { ...left, arrows: left.arrows.filter((arrow) => !ids.includes(arrow.from) && !ids.includes(arrow.to)) };
}

// A link is only copied with both of its people.
export function copyElements(layers, ids) {
  const complete = (item) => item.type !== 'link' || (ids.includes(item.from) && ids.includes(item.to));
  return Object.fromEntries(
    LAYERS.map((key) => [key, layers[key].filter((item) => ids.includes(item.id) && complete(item))])
  );
}

// Adds what was copied with ids of its own, a little below. Answers { patch, ids } with the new ids.
export function pasteElements(layers, copied, newId) {
  const source = layersOf(copied);
  const items = LAYERS.flatMap((key) => source[key]);
  if (!items.length) return null;
  const oldIds = items.flatMap((item) => [item.id, item.groupId].filter(Boolean));
  const renamed = Object.fromEntries([...new Set(oldIds)].map((id) => [id, newId()]));
  const itemIds = items.map((item) => item.id);
  const moved = shiftElements(source, itemIds, COPY_OFFSET, COPY_OFFSET);
  const rename = (item) => ({
    ...item,
    id: renamed[item.id],
    ...(item.groupId && { groupId: renamed[item.groupId] }),
    ...(item.from && { from: renamed[item.from], to: renamed[item.to] }),
  });
  return {
    ids: itemIds.map((id) => renamed[id]),
    patch: Object.fromEntries(LAYERS.map((key) => [key, [...layers[key], ...moved[key].map(rename)]])),
  };
}

export const duplicateElements = (layers, ids, newId) => pasteElements(layers, copyElements(layers, ids), newId);

// To the front or the back of its own layer.
export function reorderElement(layers, id, toFront) {
  const key = layerWith(layers, id);
  if (!key) return null;
  const item = layers[key].find((other) => other.id === id);
  const rest = layers[key].filter((other) => other.id !== id);
  return { [key]: toFront ? [...rest, item] : [item, ...rest] };
}

// Puts a team in a formation, in place of the players it had. `team`: 'player_own' (attacks right, or up on a vertical
// board) or 'player_rival', facing it.
export function applyFormation(layers, { format, name, team = 'player_own', vertical = false }, newId) {
  const slots = formationSlots(format, name);
  if (!slots) return null;
  const own = team === 'player_own';
  let shirt = 1;
  const placed = slots.map((slot) => {
    const depth = own ? slot.x : 100 - slot.x;
    const across = own ? slot.y : 100 - slot.y;
    if (!slot.goalkeeper) shirt += 1;
    return {
      id: newId(),
      type: own && slot.goalkeeper ? 'goalkeeper' : team,
      ...(vertical ? { x: across, y: 100 - depth } : { x: depth, y: across }),
      label: slot.goalkeeper ? 'GK' : String(shirt),
    };
  });
  const replaced = own ? ['player_own', 'goalkeeper'] : [team];
  return { tokens: [...layers.tokens.filter((token) => !replaced.includes(token.type)), ...placed] };
}

// What is whole inside the selection box, except what is locked.
export function elementsInside(layers, start, end) {
  const between = (value, a, b) => value >= Math.min(a, b) && value <= Math.max(a, b);
  const holds = (item) => {
    const { x, y } = boundsOf(item);
    return x.every((value) => between(value, start.x, end.x)) && y.every((value) => between(value, start.y, end.y));
  };
  return LAYERS.flatMap((key) => layers[key])
    .filter((item) => !item.locked && item.type !== 'link' && holds(item))
    .map((item) => item.id);
}

// The token closest to a point, no farther than `reach` (viewBox units).
export function nearestToken(tokens, point, dims, reach) {
  const target = toViewBox(point, dims);
  return tokens
    .filter((token) => !token.locked)
    .map((token) => {
      const center = toViewBox(token, dims);
      return { token, distance: Math.hypot(center.x - target.x, center.y - target.y) };
    })
    .filter(({ distance }) => distance <= reach)
    .sort((a, b) => a.distance - b.distance)[0]?.token;
}
