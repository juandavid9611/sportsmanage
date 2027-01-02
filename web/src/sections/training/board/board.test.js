import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM necesita la extensión (este archivo corre con `node --test`, no con Vite).
/* eslint-disable import/extensions */
import { PITCH, TOKEN_TYPES } from './config.js';
import { undo, redo, record, EMPTY_HISTORY } from './history.js';
import { stopShort, arrowCurve, curveMiddle } from './geometry.js';
import { WHOLE, panBy, zoomBy, viewBoxOf, pointFromEvent } from './view.js';
import { formationNames, formationSlots, FORMATION_FORMATS } from './formations.js';
import {
  layersOf,
  unlockAll,
  createZone,
  resizeZone,
  straighten,
  withGroups,
  createToken,
  resizeToken,
  rotateToken,
  countLocked,
  createArrow,
  nearestToken,
  reshapeArrow,
  resolveLinks,
  copyElements,
  createPolygon,
  closesPolygon,
  alignElements,
  patchElements,
  pasteElements,
  shiftElements,
  applyFormation,
  removeElements,
  reorderElement,
  elementsInside,
  duplicateElements,
  distributeElements,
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

test('mover conserva las formas y nada sale de la cancha', () => {
  const [, polygon] = shiftElements(BASE, ['p'], 95, 0).zones;
  assert.deepEqual(polygon.points, [{ x: 90, y: 0 }, { x: 100, y: 0 }, { x: 95, y: 10 }]);
  const both = shiftElements(BASE, ['a', 'b'], -50, 5).tokens;
  assert.deepEqual([both[0].x, both[1].x, both[0].y, both[2].x], [0, 40, 15, 90]);
  const [arrow] = shiftElements(BASE, ['f'], 50, 0).arrows;
  assert.deepEqual([arrow.x1, arrow.x2], [12, 100]);
  assert.equal(shiftElements(BASE, ['nada'], 1, 1), null);
  // con cuadrícula, la primera cae en ella y las demás la siguen
  const onGrid = shiftElements(BASE, ['a', 'b'], 1.3, 0, { x: 3, y: 3 }).tokens;
  assert.deepEqual([onGrid[0].x, onGrid[1].x], [12, 52]);
});

test('una flecha se curva por donde se arrastra y se puede enderezar', () => {
  const curved = { ...BASE, ...reshapeArrow(BASE, 'f', 'middle', { x: 54, y: 40 }) };
  const { start, control, end } = arrowCurve(curved.arrows[0], { width: 100, height: 100 });
  const middle = curveMiddle({ start, control, end });
  assert.deepEqual([Math.round(middle.x), Math.round(middle.y)], [54, 40]);
  assert.equal(reshapeArrow(curved, 'f', 'end', { x: 60, y: 70 }).arrows[0].y2, 70);
  assert.deepEqual(straighten(curved, 'f').arrows, BASE.arrows);
});

test('la línea entre dos jugadores los sigue, se copia con ellos y se borra con ellos', () => {
  const link = createArrow('link', { x: 10, y: 10, tokenId: 'a' }, { x: 50, y: 50, tokenId: 'b' }, 'l');
  const linked = { ...BASE, arrows: [link] };
  const moved = { ...linked, ...shiftElements(linked, ['a'], 5, 0) };
  assert.equal(resolveLinks(moved)[0].x1, 15);
  assert.equal(copyElements(linked, ['a', 'l']).arrows.length, 0);
  const { patch } = pasteElements(linked, copyElements(linked, ['a', 'b', 'l']), ids());
  assert.deepEqual([patch.arrows[1].from, patch.arrows[1].to], [patch.tokens[3].id, patch.tokens[4].id]);
  assert.equal(removeElements(linked, ['b']).arrows.length, 0);
});

test('un grupo se elige completo, se copia como otro grupo y lo bloqueado no se toca', () => {
  const grouped = { ...BASE, ...patchElements(BASE, ['a', 'z'], { groupId: 'g' }) };
  assert.deepEqual(withGroups(grouped, ['a']), ['a', 'z']);
  assert.deepEqual(withGroups(grouped, ['b']), ['b']);
  const { patch } = duplicateElements(grouped, ['a', 'z'], ids());
  assert.equal(patch.tokens[3].groupId, patch.zones[2].groupId);
  assert.notEqual(patch.tokens[3].groupId, 'g');
  const locked = { ...BASE, ...patchElements(BASE, ['a'], { locked: true }) };
  assert.deepEqual([withGroups(locked, ['a', 'b']), countLocked(locked)], [['b'], 1]);
  assert.equal(nearestToken(locked.tokens, { x: 10, y: 10 }, PITCH.full, 20), undefined);
  assert.equal(countLocked(unlockAll(locked)), 0);
});

test('alinear y repartir', () => {
  assert.deepEqual(alignElements(BASE, ['a', 'b', 'c'], 'left').tokens.map((t) => [t.x, t.y]), [[10, 10], [10, 50], [10, 90]]);
  const right = alignElements(BASE, ['a', 'z'], 'right');
  assert.deepEqual([right.tokens[0].x, right.zones[0].x], [30, 20]);
  const uneven = { ...BASE, tokens: [token('a', 10, 1), token('b', 20, 2), token('c', 90, 3)] };
  assert.deepEqual(distributeElements(uneven, ['c', 'a', 'b'], 'x').tokens.map((t) => t.x), [10, 50, 90]);
  assert.equal(distributeElements(uneven, ['a', 'b'], 'x'), null);
});

test('la flecha hacia un jugador termina en su borde', () => {
  const dims = { width: 100, height: 100 };
  assert.deepEqual(stopShort({ x: 0, y: 50 }, { x: 80, y: 50 }, dims, 20), { x: 60, y: 50 });
  assert.deepEqual(stopShort({ x: 0, y: 50 }, { x: 30, y: 50 }, dims, 20), { x: 30, y: 50 });
});

test('acercar deja quieto el punto elegido y nunca se sale del tablero', () => {
  const rect = { left: 0, top: 0, width: 200, height: 100 };
  const evt = { clientX: 50, clientY: 50 };
  const near = zoomBy(WHOLE, 2, { x: 0.25, y: 0.5 });
  assert.deepEqual(pointFromEvent(rect, evt, near), pointFromEvent(rect, evt, WHOLE));
  assert.deepEqual(zoomBy(near, 0.1), WHOLE);
  assert.deepEqual(panBy(near, 5, -5), { zoom: 2, x: 0, y: 50 });
  assert.equal(viewBoxOf(WHOLE, { width: 680, height: 440 }), '0 0 680 440');
});

test('cambiar de tamaño respeta los límites', () => {
  assert.equal(resizeZone(BASE, 'z', { x: 0, y: 0 }).zones[0].w, 3);
  assert.equal(resizeZone(BASE, 'p', { x: 0, y: 0 }), null);
  assert.equal(resizeToken(BASE, 'a', { x: 90, y: 90 }, PITCH.full).tokens[0].scale, 2.2);
  assert.equal(rotateToken(BASE, 'b', { x: 90, y: 50 }, PITCH.full).tokens[1].facing, 90);
  const cone = layersOf({ tokens: [{ id: 'k', type: 'cone', x: 50, y: 50 }] });
  assert.equal(rotateToken(cone, 'k', { x: 90, y: 50 }, PITCH.full).tokens[0].rotation, 90);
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
  assert.equal(copy.patch.tokens[3].x, 12); // la flecha está a 2 del borde y todo se corre junto
  assert.equal(copy.patch.arrows[1].x2 - copy.patch.arrows[1].x1, 88);
  assert.deepEqual(copy.patch.zones[2].points[0], { x: 2, y: 4 });
  assert.deepEqual(copy.patch.drawings[1].points[1], { x: 4, y: 6 });
  assert.equal(duplicateElements(BASE, ['nada'], ids()), null);
});

test('borrar, ordenar y seleccionar con el recuadro', () => {
  const left = removeElements(BASE, ['a', 'f']);
  assert.deepEqual(left.tokens.map((t) => t.id), ['b', 'c']);
  assert.equal(left.arrows.length, 0);
  assert.deepEqual(reorderElement(BASE, 'a', true).tokens.map((t) => t.id), ['b', 'c', 'a']);
  assert.deepEqual(reorderElement(BASE, 'c', false).tokens.map((t) => t.id), ['c', 'a', 'b']);
  assert.deepEqual(elementsInside(BASE, { x: 60, y: 60 }, { x: 0, y: 0 }), ['a', 'b', 'z', 'p', 'd']);
});

const PLAYERS = { f11: 11, f9: 9, f8: 8, f7: 7, f5: 5 };

test('cada formación tiene los jugadores de su formato y ninguno encima de otro', () => {
  FORMATION_FORMATS.forEach((format) =>
    formationNames(format).forEach((name) => {
      const slots = formationSlots(format, name);
      assert.equal(slots.length, PLAYERS[format], `${format} ${name}`);
      assert.equal(new Set(slots.map((slot) => `${slot.x}-${slot.y}`)).size, slots.length, name);
    })
  );
  assert.equal(formationSlots('f11', 'no existe'), null);
});

test('una formación reemplaza solo a su equipo; la rival queda de frente', () => {
  const own = applyFormation(BASE, { format: 'f7', name: '2-3-1' }, ids()).tokens;
  assert.deepEqual(own.map((t) => t.type).slice(0, 2), ['player_rival', 'goalkeeper']);
  assert.deepEqual(own.slice(1).map((t) => t.label), ['GK', '2', '3', '4', '5', '6', '7']);
  const rival = applyFormation(BASE, { format: 'f7', name: '2-3-1', team: 'player_rival' }, ids()).tokens;
  assert.deepEqual([rival.length, rival[2].x, rival[2].type], [9, 92, 'player_rival']);
  const up = applyFormation(BASE, { format: 'f7', name: '2-3-1', vertical: true }, ids()).tokens;
  assert.deepEqual([up[1].x, up[1].y], [50, 92]);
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

test('cada figura de la barra tiene su propio tipo', () => {
  assert.equal(new Set(TOKEN_TYPES.map((item) => item.type)).size, TOKEN_TYPES.length);
});

test('a zone is drawn with the chosen look, and the usual one without it', () => {
  const look = { color: '#ef5350', style: 'hatch' };
  const drawn = createZone('circle', { x: 50, y: 50 }, { x: 60, y: 50 }, 'z', look);
  assert.equal(drawn.color, look.color);
  assert.equal(drawn.style, look.style);
  const points = [{ x: 0, y: 0 }, { x: 10, y: 0 }, { x: 5, y: 10 }];
  assert.equal(createPolygon(points, 'p', look).style, 'hatch');
  assert.equal(createPolygon(points, 'p').style, 'solid');
});
