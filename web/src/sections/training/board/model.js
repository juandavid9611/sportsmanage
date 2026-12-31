/* eslint-disable import/extensions */
// What can be done to a drawing. Pure functions: they take its layers ({ tokens, arrows, zones, drawings }) and answer
// only the layers that change, or null when there is nothing to do. New ids come from `newId`.
import { formationSlots } from './formations.js';
import { clamp, round2, toViewBox, tokenFootprint, MAX_TOKEN_SCALE, MIN_TOKEN_SCALE } from './geometry.js';
import { PLAYER_TYPES, DEFAULT_ZONE_COLOR, DEFAULT_MARKER_COLOR, POLYGON_CLOSE_THRESHOLD } from './config.js';

export const LAYERS = ['tokens', 'arrows', 'zones', 'drawings'];

const DUPLICATE_OFFSET = 4;
const inside = (value) => clamp(value, 0, 100);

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

export const createArrow = (type, start, end, id) => ({ id, type, x1: start.x, y1: start.y, x2: end.x, y2: end.y });

// The zone dragged from one point to another.
export function createZone(subtype, start, end, id) {
  const look = { color: DEFAULT_ZONE_COLOR, style: 'solid' };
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

export const createPolygon = (points, id) => ({
  id,
  type: 'zone_polygon',
  points,
  x: points[0].x,
  y: points[0].y,
  color: DEFAULT_ZONE_COLOR,
  style: 'solid',
});

// Clicking back near the first vertex closes the shape, once it is at least a triangle.
export const closesPolygon = (points, point) =>
  points.length >= 3 && Math.hypot(point.x - points[0].x, point.y - points[0].y) <= POLYGON_CLOSE_THRESHOLD;

// ----------------------------------------------------------------------

export const updateToken = (layers, id, change) => updateIn(layers, 'tokens', id, () => change);
export const updateZone = (layers, id, change) => updateIn(layers, 'zones', id, () => change);

export function moveElement(layers, id, point) {
  const key = layerWith(layers, id);
  if (key === 'tokens') return updateIn(layers, key, id, () => point);
  if (key !== 'zones') return null;
  return updateIn(layers, key, id, (zone) => ({
    x: point.x,
    y: point.y,
    ...(zone.type === 'zone_polygon' && {
      points: zone.points.map((p) => ({
        x: round2(inside(p.x + point.x - zone.x)),
        y: round2(inside(p.y + point.y - zone.y)),
      })),
    }),
  }));
}

// `positions`: where each token of the group was when the drag started.
export const moveGroup = (layers, positions, dx, dy) => ({
  tokens: layers.tokens.map((item) =>
    positions[item.id]
      ? { ...item, x: inside(positions[item.id].x + dx), y: inside(positions[item.id].y + dy) }
      : item
  ),
});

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

export const removeElements = (layers, ids) =>
  Object.fromEntries(LAYERS.map((key) => [key, layers[key].filter((item) => !ids.includes(item.id))]));

function shifted(item, offset) {
  const move = (value) => inside(value + offset);
  return {
    ...item,
    ...('x' in item && { x: move(item.x), y: move(item.y) }),
    ...('x1' in item && { x1: move(item.x1), y1: move(item.y1), x2: move(item.x2), y2: move(item.y2) }),
    // The shape of a polygon or a stroke lives in its points: without moving them the copy would hide the original.
    ...(item.points && { points: item.points.map((p) => ({ ...p, x: move(p.x), y: move(p.y) })) }),
  };
}

// Copies of the elements, a little below. Answers { patch, ids } with the ids of the copies.
export function duplicateElements(layers, ids, newId) {
  const patch = {};
  const copies = [];
  LAYERS.forEach((key) => {
    const clones = layers[key]
      .filter((item) => ids.includes(item.id))
      .map((item) => ({ ...shifted(item, DUPLICATE_OFFSET), id: newId() }));
    if (!clones.length) return;
    patch[key] = [...layers[key], ...clones];
    copies.push(...clones.map((item) => item.id));
  });
  return copies.length ? { patch, ids: copies } : null;
}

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

export function tokensInside(layers, start, end) {
  const between = (value, a, b) => value >= Math.min(a, b) && value <= Math.max(a, b);
  return layers.tokens
    .filter((token) => between(token.x, start.x, end.x) && between(token.y, start.y, end.y))
    .map((token) => token.id);
}
