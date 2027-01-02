// What part of the board is seen: { zoom, x, y }, with its corner as a percentage. Pure functions.
/* eslint-disable import/extensions */
import { clamp, round2 } from './geometry.js';

export const WHOLE = { zoom: 1, x: 0, y: 0 };
export const MAX_ZOOM = 4;

const settle = ({ zoom, x, y }) => {
  const room = 100 - 100 / zoom;
  return { zoom, x: clamp(x, 0, room), y: clamp(y, 0, room) };
};

// A point of the screen as a percentage of the pitch. `rect`: the board on screen (getBoundingClientRect).
export const pointFromEvent = (rect, evt, view = WHOLE) => ({
  x: round2(clamp(view.x + ((evt.clientX - rect.left) / rect.width) * (100 / view.zoom), 0, 100)),
  y: round2(clamp(view.y + ((evt.clientY - rect.top) / rect.height) * (100 / view.zoom), 0, 100)),
});

// `at`: the place of the board that stays still, as a fraction of what is seen.
export function zoomBy(view, factor, at = { x: 0.5, y: 0.5 }) {
  const zoom = clamp(view.zoom * factor, 1, MAX_ZOOM);
  const change = 100 / view.zoom - 100 / zoom;
  return settle({ zoom, x: view.x + change * at.x, y: view.y + change * at.y });
}

// `dx`, `dy`: how far the finger moved, as a fraction of the board.
export const panBy = (view, dx, dy) =>
  settle({ zoom: view.zoom, x: view.x - (dx * 100) / view.zoom, y: view.y - (dy * 100) / view.zoom });

export const viewBoxOf = (view, dims) =>
  [view.x * dims.width, view.y * dims.height, (dims.width * 100) / view.zoom, (dims.height * 100) / view.zoom]
    .map((value) => value / 100)
    .join(' ');
