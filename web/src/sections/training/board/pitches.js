// The pitches of the board, in real metres. Pure functions.
//
// `pitch` is what a drawing stores: { format, area, orientation, style, length, width, division, cols, rows }.
// Lengths run along the field (goal to goal). Drawings made before it existed have none, and keep the old pitch of
// `pitchMode` (see config.js) until somebody chooses another.

// eslint-disable-next-line import/extensions
import { PLAYER_TYPES } from './config.js';

// Usual sizes; each club can type its own. `box` and `goalArea` are [depth, width].
export const FORMATS = {
  f11: { length: 105, width: 68, box: [16.5, 40.3], goalArea: [5.5, 18.3], goal: 7.3, circle: 9.15, spot: 11 },
  f9: { length: 73, width: 46, box: [13, 32], goalArea: [4.5, 14], goal: 5, circle: 7, spot: 9 },
  f8: { length: 65, width: 45, box: [12, 29], goalArea: [4, 14], goal: 6, circle: 6, spot: 9 },
  f7: { length: 60, width: 40, box: [11, 26], goalArea: [4, 13], goal: 6, circle: 6, spot: 9 },
  f5: { length: 40, width: 20, box: [6, 14], goalArea: null, goal: 3, circle: 3, spot: 6 },
  futsal: { length: 40, width: 20, box: null, arcs: 6, goalArea: null, goal: 3, circle: 3, spot: 6 },
};

export const AREAS = ['full', 'half_left', 'half_right', 'third', 'box', 'free'];
export const ORIENTATIONS = ['horizontal', 'vertical'];
export const PITCH_STYLES = ['grass', 'board', 'white'];
export const DIVISIONS = ['none', 'thirds', 'lanes', 'half_spaces', 'zones18', 'grid'];

export const SIZE_LIMITS = { min: 5, max: 120 };
export const GRID_LIMITS = { min: 1, max: 12 };

const VIEW = { width: 680, height: 440 }; // the largest board, in viewBox units
const MARGIN = 0.025; // around a marked pitch, so its lines and goals are seen whole

export const DEFAULT_PITCH = {
  format: 'f11',
  area: 'half_right',
  orientation: 'horizontal',
  style: 'grass',
  length: 105,
  width: 68,
  division: 'none',
  cols: 4,
  rows: 3,
};

const oneOf = (options, value, fallback) => (options.includes(value) ? value : fallback);
const within = ({ min, max }, value, fallback) =>
  Number(value) >= min && Number(value) <= max ? Number(value) : fallback;

// A complete pitch from whatever was stored; null for a drawing of the old pitch.
export function readPitch(stored) {
  if (!stored) return null;
  const format = oneOf(Object.keys(FORMATS), stored.format, 'f11');
  return {
    ...stored,
    format,
    area: oneOf(AREAS, stored.area, 'full'),
    orientation: oneOf(ORIENTATIONS, stored.orientation, 'horizontal'),
    style: oneOf(PITCH_STYLES, stored.style, 'grass'),
    length: within(SIZE_LIMITS, stored.length, FORMATS[format].length),
    width: within(SIZE_LIMITS, stored.width, FORMATS[format].width),
    division: oneOf(DIVISIONS, stored.division, 'none'),
    cols: Math.round(within(GRID_LIMITS, stored.cols, DEFAULT_PITCH.cols)),
    rows: Math.round(within(GRID_LIMITS, stored.rows, DEFAULT_PITCH.rows)),
  };
}

// The part of the field that is drawn, in metres: { x, y, length, width }.
export function pitchWindow({ format, area, length, width }) {
  const { box } = FORMATS[format];
  const depth = Math.min(box ? box[0] * 1.35 : length * 0.25, length);
  const across = Math.min(box ? box[1] * 1.2 : width, width);
  switch (area) {
    case 'half_left':
      return { x: 0, y: 0, length: length / 2, width };
    case 'half_right':
      return { x: length / 2, y: 0, length: length / 2, width };
    case 'third':
      return { x: (length * 2) / 3, y: 0, length: length / 3, width };
    case 'box':
      return { x: length - depth, y: (width - across) / 2, length: depth, width: across };
    default:
      return { x: 0, y: 0, length, width };
  }
}

// How it is laid out on the board: the viewBox, how many metres a unit is, and what is shown with its margin.
export function pitchLayout(pitch) {
  const view = pitchWindow(pitch);
  const margin = pitch.area === 'free' ? 0 : pitch.length * MARGIN;
  const shown = {
    x: view.x - margin,
    y: view.y - margin,
    length: view.length + 2 * margin,
    width: view.width + 2 * margin,
  };
  const scale = Math.min(VIEW.width / shown.length, VIEW.height / shown.width);
  const long = Math.round(shown.length * scale);
  const short = Math.round(shown.width * scale);
  const vertical = pitch.orientation === 'vertical';
  return {
    dims: { width: vertical ? short : long, height: vertical ? long : short, metersPerUnit: 1 / scale, dark: pitch.style === 'board' },
    view,
    shown,
    scale,
    vertical,
  };
}

// Where the dividing lines go, in metres of the whole field: { xs, ys, labels: [{ x, y, text }] }.
export function divisionLines(pitch) {
  const { length, width, division, cols, rows, format } = pitch;
  const parts = (count, size, from = 0) =>
    Array.from({ length: count - 1 }, (_, i) => from + (size * (i + 1)) / count);
  const none = { xs: [], ys: [], labels: [] };

  if (division === 'thirds') return { ...none, xs: parts(3, length) };
  if (division === 'lanes') return { ...none, ys: parts(3, width) };
  if (division === 'half_spaces') {
    const { box, goalArea } = FORMATS[format];
    if (pitch.area === 'free' || !box || !goalArea || box[1] >= width) return { ...none, ys: parts(5, width) };
    const from = (size) => [(width - size) / 2, (width + size) / 2];
    return { ...none, ys: [...from(box[1]), ...from(goalArea[1])].sort((a, b) => a - b) };
  }
  if (division === 'zones18') {
    const labels = Array.from({ length: 18 }, (_, i) => ({
      x: (length * (Math.floor(i / 3) + 0.5)) / 6,
      y: (width * ((i % 3) + 0.5)) / 3,
      text: String(i + 1),
    }));
    return { xs: parts(6, length), ys: parts(3, width), labels };
  }
  if (division === 'grid') {
    const view = pitchWindow(pitch);
    return { ...none, xs: parts(cols, view.length, view.x), ys: parts(rows, view.width, view.y) };
  }
  return none;
}

// ----------------------------------------------------------------------

const round1 = (value) => Math.round(value * 10) / 10;

// Metres of a rectangle, circle or free zone: { length, width, area }, both sides as seen on the board.
export function zoneMeasures(zone, dims) {
  const metersX = (dims.width * dims.metersPerUnit) / 100;
  const metersY = (dims.height * dims.metersPerUnit) / 100;
  if (zone.type === 'zone_rect') {
    const [a, b] = [zone.w * metersX, zone.h * metersY];
    return { length: round1(Math.max(a, b)), width: round1(Math.min(a, b)), area: a * b };
  }
  if (zone.type === 'zone_circle') {
    const diameter = 2 * zone.r * metersX; // the radius is a percentage of the board's width
    return { length: round1(diameter), width: round1(diameter), area: (Math.PI * diameter ** 2) / 4 };
  }
  const points = zone.points.map((p) => [p.x * metersX, p.y * metersY]);
  const area = points.reduce((sum, [x, y], i) => {
    const [nextX, nextY] = points[(i + 1) % points.length];
    return sum + x * nextY - nextX * y;
  }, 0);
  return { length: null, width: null, area: Math.abs(area / 2) };
}

export function isInsideZone(point, zone, dims) {
  if (zone.type === 'zone_rect') {
    return point.x >= zone.x && point.x <= zone.x + zone.w && point.y >= zone.y && point.y <= zone.y + zone.h;
  }
  if (zone.type === 'zone_circle') {
    const dy = ((point.y - zone.y) * dims.height) / dims.width;
    return Math.hypot(point.x - zone.x, dy) <= zone.r;
  }
  let inside = false;
  zone.points.forEach((a, i) => {
    const b = zone.points[(i + 1) % zone.points.length];
    if (a.y > point.y !== b.y > point.y && point.x < ((b.x - a.x) * (point.y - a.y)) / (b.y - a.y) + a.x) {
      inside = !inside;
    }
  });
  return inside;
}

export const areaPerPlayer = (area, players) => (players > 0 ? Math.round(area / players) : null);

// ----------------------------------------------------------------------

// The same drawing after turning the board: attacking right becomes attacking up, and back.
// `from` and `to` are the viewBox before and after.
export function turnDrawing(layers, toVertical, from, to) {
  const turn = ({ x, y }) => (toVertical ? { x: y, y: 100 - x } : { x: 100 - y, y: x });
  const degrees = toVertical ? -90 : 90;
  const angle = (value) => (((value || 0) + degrees) % 360 + 360) % 360;

  return {
    tokens: layers.tokens.map((token) => ({
      ...token,
      ...turn(token),
      // material turns with the board; people and texts stay upright
      ...(token.facing !== undefined && token.facing !== null
        ? { facing: angle(token.facing) }
        : ![...PLAYER_TYPES, 'text'].includes(token.type) && { rotation: angle(token.rotation) }),
    })),
    arrows: layers.arrows.map((arrow) => {
      const start = turn({ x: arrow.x1, y: arrow.y1 });
      const end = turn({ x: arrow.x2, y: arrow.y2 });
      const control = arrow.cx !== undefined && turn({ x: arrow.cx, y: arrow.cy });
      return {
        ...arrow,
        x1: start.x,
        y1: start.y,
        x2: end.x,
        y2: end.y,
        ...(control && { cx: control.x, cy: control.y }),
      };
    }),
    zones: layers.zones.map((zone) => {
      if (zone.type === 'zone_rect') {
        const corner = turn(toVertical ? { x: zone.x + zone.w, y: zone.y } : { x: zone.x, y: zone.y + zone.h });
        return { ...zone, ...corner, w: zone.h, h: zone.w };
      }
      return {
        ...zone,
        ...turn(zone),
        ...(zone.r && { r: (zone.r * from.width) / to.width }),
        ...(zone.points && { points: zone.points.map((p) => ({ ...p, ...turn(p) })) }),
      };
    }),
    drawings: layers.drawings.map((drawing) => ({
      ...drawing,
      points: drawing.points.map((p) => ({ ...p, ...turn(p) })),
    })),
  };
}
