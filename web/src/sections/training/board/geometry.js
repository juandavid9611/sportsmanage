// Geometry of the tactical board. Points are stored as a percentage of the pitch (0 to 100). Pure functions.
// eslint-disable-next-line import/extensions
import { BALL_RADIUS, TOKEN_RADIUS } from './config.js';

export function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

// Every stored coordinate on the board goes through this — raw pointer math
// (division, atan2, hypot...) produces ~16-digit floats, and a freehand
// stroke or a multi-step sequence can accumulate thousands of them. Two
// decimal places is already finer than a pitch diagram needs, and keeps the
// saved diagram well clear of the API's payload-size limit.
export function round2(value) {
  return Math.round(value * 100) / 100;
}

export function toViewBox(point, dims) {
  return { x: (point.x / 100) * dims.width, y: (point.y / 100) * dims.height };
}

export function pathFromPoints(points, dims) {
  if (!points.length) return '';
  return points
    .map((point, index) => {
      const p = toViewBox(point, dims);
      return `${index === 0 ? 'M' : 'L'} ${p.x} ${p.y}`;
    })
    .join(' ');
}

export function zoneHandlePoint(zone, dims) {
  if (zone.type === 'zone_rect') {
    return toViewBox({ x: zone.x + zone.w, y: zone.y + zone.h }, dims);
  }
  return toViewBox({ x: zone.x + zone.r, y: zone.y }, dims);
}

export const MIN_TOKEN_SCALE = 0.55;
export const MAX_TOKEN_SCALE = 2.2;

// Base "footprint" radius (at scale 1) used to place each token's resize
// handle and to derive a new scale from how far the handle is dragged.
export const TOKEN_FOOTPRINT = {
  ball: BALL_RADIUS + 5,
  cone: 16,
  mini_goal: 19,
  hurdle: 20,
  pole: 16,
  ladder: 23,
  marker: 13,
  agility_ring: 17,
  mat: 20,
  dummy: 21,
  goal_f7: 26,
  goal_f11: 32,
  plate: 14,
  rebounder: 20,
  bibs: 17,
};

export function tokenFootprint(type) {
  return TOKEN_FOOTPRINT[type] || TOKEN_RADIUS + 5;
}

export function tokenHandlePoint(center, type, scale) {
  const offset = tokenFootprint(type) * scale * Math.SQRT1_2;
  return { x: center.x + offset, y: center.y + offset };
}

// The rotate handle sits above the token (angle 0 == pointing up) and turns
// with it, so it always shows the current facing direction while dragging.
export function tokenRotateAnchor(center, type, scale, rotation) {
  const rad = ((rotation - 90) * Math.PI) / 180;
  const dist = tokenFootprint(type) * scale;
  return { x: center.x + dist * Math.cos(rad), y: center.y + dist * Math.sin(rad) };
}

export function tokenRotateHandlePoint(center, type, scale, rotation) {
  const rad = ((rotation - 90) * Math.PI) / 180;
  const dist = tokenFootprint(type) * scale + 16;
  return { x: center.x + dist * Math.cos(rad), y: center.y + dist * Math.sin(rad) };
}

export function pentagonPoints(cx, cy, r, rotationDeg = -90) {
  const pts = [];
  for (let i = 0; i < 5; i += 1) {
    const angle = ((rotationDeg + i * 72) * Math.PI) / 180;
    pts.push([cx + r * Math.cos(angle), cy + r * Math.sin(angle)]);
  }
  return pts;
}

// ----------------------------------------------------------------------
// Lines. An arrow may have a control point (cx, cy): then it is a quadratic curve.

const pointOnCurve = ({ start, control, end }, t) => ({
  x: (1 - t) ** 2 * start.x + 2 * (1 - t) * t * control.x + t ** 2 * end.x,
  y: (1 - t) ** 2 * start.y + 2 * (1 - t) * t * control.y + t ** 2 * end.y,
});

// Its ends and control in viewBox units. A straight one has its control in the middle.
export function arrowCurve(arrow, dims) {
  const start = toViewBox({ x: arrow.x1, y: arrow.y1 }, dims);
  const end = toViewBox({ x: arrow.x2, y: arrow.y2 }, dims);
  const curved = typeof arrow.cx === 'number';
  const control = curved
    ? toViewBox({ x: arrow.cx, y: arrow.cy }, dims)
    : { x: (start.x + end.x) / 2, y: (start.y + end.y) / 2 };
  return { start, control, end, curved };
}

export const curveMiddle = (curve) => pointOnCurve(curve, 0.5);

// Degrees of the line where it ends, for its head.
export function endAngle({ start, control, end, curved }) {
  const from = curved ? control : start;
  return (Math.atan2(end.y - from.y, end.x - from.x) * 180) / Math.PI;
}

export const curvePath = ({ start, control, end, curved }) =>
  curved
    ? `M ${start.x} ${start.y} Q ${control.x} ${control.y} ${end.x} ${end.y}`
    : `M ${start.x} ${start.y} L ${end.x} ${end.y}`;

export function zigzagPath(curve, segments = 6, amplitude = 6) {
  let d = `M ${curve.start.x} ${curve.start.y}`;
  for (let i = 1; i <= segments; i += 1) {
    const t = i / segments;
    const p = pointOnCurve(curve, t);
    const next = pointOnCurve(curve, Math.min(1, t + 0.01));
    const before = pointOnCurve(curve, t - 0.01);
    const length = Math.hypot(next.x - before.x, next.y - before.y) || 1;
    const side = i === segments ? 0 : (i % 2 === 0 ? -1 : 1) * amplitude;
    d += ` L ${p.x - ((next.y - before.y) / length) * side} ${p.y + ((next.x - before.x) / length) * side}`;
  }
  return d;
}

// Control point that makes the curve pass through `middle` (percent of the pitch).
export const controlThrough = (arrow, middle) => ({
  cx: round2(2 * middle.x - (arrow.x1 + arrow.x2) / 2),
  cy: round2(2 * middle.y - (arrow.y1 + arrow.y2) / 2),
});

// Where the shadow a defender covers falls: a wedge in front of them.
export function coverShadowPath(center, length = 120, halfAngle = 16) {
  const rad = (halfAngle * Math.PI) / 180;
  const [dx, dy] = [length * Math.sin(rad), length * Math.cos(rad)];
  return `M ${center.x} ${center.y} L ${center.x - dx} ${center.y - dy} A ${length} ${length} 0 0 1 ${center.x + dx} ${center.y - dy} Z`;
}

// ----------------------------------------------------------------------

// Every handle of the selected element: [{ handle, x, y }] in viewBox units.
export function handlesOf(item, dims) {
  if (item.type === 'link') return [];
  if ('x1' in item) {
    const curve = arrowCurve(item, dims);
    return [
      { handle: 'start', ...curve.start },
      { handle: 'end', ...curve.end },
      { handle: 'middle', ...curveMiddle(curve) },
    ];
  }
  if (item.type === 'zone_rect' || item.type === 'zone_circle') return [{ handle: 'resize', ...zoneHandlePoint(item, dims) }];
  if (item.points) return [];
  const center = toViewBox(item, dims);
  const scale = item.scale || 1;
  return [
    { handle: 'rotate', ...tokenRotateHandlePoint(center, item.type, scale, item.facing ?? item.rotation ?? 0) },
    { handle: 'resize', ...tokenHandlePoint(center, item.type, scale) },
  ];
}

export function deleteBadgePoint(item, dims) {
  if ('x1' in item) {
    const middle = curveMiddle(arrowCurve(item, dims));
    return { x: middle.x, y: middle.y - 24 };
  }
  if (item.points) return toViewBox(item.points[0], dims);
  if (item.type.startsWith('zone_')) return toViewBox(item, dims);
  const center = toViewBox(item, dims);
  const offset = tokenFootprint(item.type) * (item.scale || 1) * 0.75;
  return { x: center.x - offset, y: center.y - offset };
}

// An arrow that goes to a piece ends at its edge, where its head can be seen.
export function stopShort(from, to, dims, gap = TOKEN_RADIUS + 6) {
  const start = toViewBox(from, dims);
  const end = toViewBox(to, dims);
  const length = Math.hypot(end.x - start.x, end.y - start.y);
  if (length <= gap * 2) return to;
  const part = 1 - gap / length;
  return { x: round2(from.x + (to.x - from.x) * part), y: round2(from.y + (to.y - from.y) * part) };
}
