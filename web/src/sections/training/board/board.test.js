import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM necesita la extensión (este archivo corre con `node --test`, no con Vite).
/* eslint-disable import/extensions */
import { PITCH, FORMATIONS } from './config.js';
import { undo, redo, record, EMPTY_HISTORY } from './history.js';
import {
  layersOf,
  moveGroup,
  createZone,
  resizeZone,
  createToken,
  moveElement,
  resizeToken,
  rotateToken,
  tokensInside,
  createPolygon,
  closesPolygon,
  applyFormation,
  removeElements,
  reorderElement,
  duplicateElements,
} from './model.js';

const token = (id, x, y, extra) => ({ id, type: 'player_own', x, y, label: '1', ...extra });
const BASE = layersOf({
  tokens: [token('a', 10, 10), token('b', 50, 50), { id: 'c', type: 'player_rival', x: 90, y: 90, label: '1' }],
  arrows: [{ id: 'f', type: 'pass', x1: 10, y1: 10, x2: 98, y2: 20 }],
  zones: [
    { id: 'z', type: 'zone_rect', x: 20, y: 20, w: 10, h: 10 },
    createPolygon([{ x: 0, y: 0 }, { x: 10, y: 0 }, { x: 5, y: 10 }], 'p'),
  ],
  drawings: [{ id: 'd', color: '#212121', points: [{ x: 1, y: 1 }, { x: 2, y: 2 }] }],
});
const ids = () => {
  let next = 0;
  return () => {
    next += 1;
    return `nuevo${next}`;
  };
};

test('numera cada equipo por aparte', () => {
  const at = { x: 1, y: 2 };
  assert.equal(createToken(BASE, 'player_own', at, 'x').label, '3');
  assert.equal(createToken(BASE, 'player_rival', at, 'x').label, '2');
  assert.equal(createToken(BASE, 'goalkeeper', at, 'x').label, 'GK');
  assert.equal(createToken(BASE, 'cone', at, 'x').label, '');
});

test('mover un polígono mueve su forma y nada sale de la cancha', () => {
  const [, polygon] = moveElement(BASE, 'p', { x: 95, y: 0 }).zones;
  assert.deepEqual(polygon.points, [{ x: 95, y: 0 }, { x: 100, y: 0 }, { x: 100, y: 10 }]);
  assert.deepEqual(moveGroup(BASE, { a: { x: 10, y: 10 } }, -50, 5).tokens[0].x, 0);
  assert.equal(moveElement(BASE, 'f', { x: 1, y: 1 }), null);
});

test('cambiar de tamaño respeta los límites', () => {
  assert.equal(resizeZone(BASE, 'z', { x: 0, y: 0 }).zones[0].w, 3);
  assert.equal(resizeZone(BASE, 'p', { x: 0, y: 0 }), null);
  assert.equal(resizeToken(BASE, 'a', { x: 90, y: 90 }, PITCH.full).tokens[0].scale, 2.2);
  assert.equal(rotateToken(BASE, 'b', { x: 90, y: 50 }, PITCH.full).tokens[1].rotation, 90);
});

test('una zona dibujada hacia atrás queda bien ubicada', () => {
  const zone = createZone('rect', { x: 50, y: 50 }, { x: 20, y: 30 }, 'z');
  assert.deepEqual([zone.x, zone.y, zone.w, zone.h], [20, 30, 30, 20]);
  assert.equal(closesPolygon([{ x: 0, y: 0 }, { x: 9, y: 0 }], { x: 0, y: 0 }), false);
  assert.equal(closesPolygon([{ x: 0, y: 0 }, { x: 9, y: 0 }, { x: 9, y: 9 }], { x: 1, y: 1 }), true);
});

test('duplicar copia cualquier elemento con id nuevo y lo corre un poco', () => {
  const copy = duplicateElements(BASE, ['a', 'f', 'p', 'd'], ids());
  assert.equal(copy.ids.length, 4);
  assert.equal(copy.patch.tokens[3].x, 14);
  assert.equal(copy.patch.arrows[1].x2, 100);
  assert.deepEqual(copy.patch.zones[2].points[0], { x: 4, y: 4 });
  assert.deepEqual(copy.patch.drawings[1].points[1], { x: 6, y: 6 });
  assert.equal(duplicateElements(BASE, ['nada'], ids()), null);
});

test('borrar, ordenar y seleccionar con el recuadro', () => {
  const left = removeElements(BASE, ['a', 'f']);
  assert.deepEqual(left.tokens.map((t) => t.id), ['b', 'c']);
  assert.equal(left.arrows.length, 0);
  assert.deepEqual(reorderElement(BASE, 'a', true).tokens.map((t) => t.id), ['b', 'c', 'a']);
  assert.deepEqual(reorderElement(BASE, 'c', false).tokens.map((t) => t.id), ['c', 'a', 'b']);
  assert.deepEqual(tokensInside(BASE, { x: 60, y: 60 }, { x: 0, y: 0 }), ['a', 'b']);
});

test('una formación reemplaza al equipo propio y respeta al rival', () => {
  Object.keys(FORMATIONS).forEach((key) => {
    const { tokens } = applyFormation(BASE, key, ids());
    assert.equal(tokens.length, 12, key);
    assert.deepEqual(tokens.slice(1).map((t) => t.label), ['GK', '1', '2', '3', '4', '5', '6', '7', '8', '9', '10']);
  });
});

test('deshacer y rehacer', () => {
  let history = EMPTY_HISTORY;
  for (let i = 0; i < 60; i += 1) history = record(history, i);
  assert.equal(history.past.length, 50);
  const back = undo(history, 60);
  assert.equal(back.drawing, 59);
  const again = redo(back.history, back.drawing);
  assert.equal(again.drawing, 60);
  assert.deepEqual(again.history, history);
  assert.equal(undo(EMPTY_HISTORY, 1), null);
  assert.deepEqual(record(back.history, 'x').future, []);
});
