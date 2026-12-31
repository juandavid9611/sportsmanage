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

// `rect`: the board on screen (getBoundingClientRect).
export function pointFromEvent(rect, evt) {
  return {
    x: round2(clamp(((evt.clientX - rect.left) / rect.width) * 100, 0, 100)),
    y: round2(clamp(((evt.clientY - rect.top) / rect.height) * 100, 0, 100)),
  };
}

export function toViewBox(point, dims) {
  return { x: (point.x / 100) * dims.width, y: (point.y / 100) * dims.height };
}

export function zigzagPath(x1, y1, x2, y2, segments = 6, amplitude = 6) {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len = Math.hypot(dx, dy) || 1;
  const px = -dy / len;
  const py = dx / len;
  let d = `M ${x1} ${y1}`;
  for (let i = 1; i <= segments; i += 1) {
    const t = i / segments;
    const bx = x1 + dx * t;
    const by = y1 + dy * t;
    const offset = i === segments ? 0 : i % 2 === 0 ? -amplitude : amplitude;
    d += ` L ${bx + px * offset} ${by + py * offset}`;
  }
  return d;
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

// Where the quick-delete badge sits for whichever single element is
// selected, so removing a piece never requires reaching for the toolbar's
// trash icon — a fixed spot near the piece itself (top-left of a token,
// opposite the resize handle on a zone, the midpoint of an arrow, the first
// point of a freehand line), not following token rotation on purpose: it's
// a UI control, not part of the diagram.
export function deleteBadgePoint(selectedId, tokens, zones, arrows, drawings, dims) {
  const token = tokens.find((item) => item.id === selectedId);
  if (token) {
    const center = toViewBox(token, dims);
    const offset = tokenFootprint(token.type) * (token.scale || 1);
    return { x: center.x - offset * 0.75, y: center.y - offset * 0.75 };
  }
  const zone = zones.find((item) => item.id === selectedId);
  if (zone) {
    return toViewBox({ x: zone.x, y: zone.y }, dims);
  }
  const arrow = arrows.find((item) => item.id === selectedId);
  if (arrow) {
    const p1 = toViewBox({ x: arrow.x1, y: arrow.y1 }, dims);
    const p2 = toViewBox({ x: arrow.x2, y: arrow.y2 }, dims);
    return { x: (p1.x + p2.x) / 2, y: (p1.y + p2.y) / 2 - 16 };
  }
  const drawing = drawings.find((item) => item.id === selectedId);
  if (drawing?.points?.length) {
    return toViewBox(drawing.points[0], dims);
  }
  return null;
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
