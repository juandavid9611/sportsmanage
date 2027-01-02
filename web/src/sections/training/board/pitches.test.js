import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM necesita la extensión (este archivo corre con `node --test`, no con Vite).
/* eslint-disable import/extensions */
import { layersOf } from './model.js';
import {
  AREAS,
  FORMATS,
  DIVISIONS,
  readPitch,
  pitchLayout,
  turnDrawing,
  zoneMeasures,
  isInsideZone,
  areaPerPlayer,
  divisionLines,
  DEFAULT_PITCH,
} from './pitches.js';

const pitch = (extra) => readPitch({ ...DEFAULT_PITCH, ...extra });
const near = (a, b, delta = 0.6) => assert.ok(Math.abs(a - b) <= delta, `${a} no es ${b}`);

test('una cancha guardada con datos raros se lee completa', () => {
  assert.equal(readPitch(null), null);
  const read = readPitch({ format: 'x', area: 7, length: 9999, width: '20', cols: 2.6, futuro: 1 });
  assert.deepEqual([read.format, read.area, read.length, read.width, read.cols], ['f11', 'full', 105, 20, 3]);
  assert.equal(read.futuro, 1);
});

test('todas las canchas caben en el tablero y conservan sus proporciones', () => {
  Object.entries(FORMATS).forEach(([format, { length, width }]) =>
    AREAS.forEach((area) => {
      const flat = pitchLayout(pitch({ format, area, length, width }));
      const up = pitchLayout(pitch({ format, area, length, width, orientation: 'vertical' }));
      assert.ok(flat.dims.width <= 680 && flat.dims.height <= 440);
      assert.deepEqual([up.dims.width, up.dims.height], [flat.dims.height, flat.dims.width]);
      near(flat.dims.width * flat.dims.metersPerUnit, flat.shown.length);
      near(flat.dims.height * flat.dims.metersPerUnit, flat.shown.width);
    })
  );
});

test('un espacio libre mide exactamente lo que se escribe', () => {
  const { dims, view } = pitchLayout(pitch({ area: 'free', length: 30, width: 20 }));
  assert.deepEqual([view.length, view.width], [30, 20]);
  const all = zoneMeasures({ type: 'zone_rect', x: 0, y: 0, w: 100, h: 100 }, dims);
  assert.deepEqual([all.length, all.width], [30, 20]);
  near(all.area, 600, 2);
  assert.equal(areaPerPlayer(600, 8), 75);
  assert.equal(areaPerPlayer(600, 0), null);
});

test('mide círculos y zonas libres, y sabe quién está adentro', () => {
  const { dims } = pitchLayout(pitch({ area: 'free', length: 40, width: 20 }));
  const circle = { type: 'zone_circle', x: 50, y: 50, r: 10 };
  near(zoneMeasures(circle, dims).length, 8);
  assert.equal(isInsideZone({ x: 50, y: 69 }, circle, dims), true); // 3,8 m hacia abajo
  assert.equal(isInsideZone({ x: 50, y: 72 }, circle, dims), false);
  const triangle = { type: 'zone_polygon', points: [{ x: 0, y: 0 }, { x: 100, y: 0 }, { x: 0, y: 100 }] };
  near(zoneMeasures(triangle, dims).area, 400, 2);
  assert.equal(isInsideZone({ x: 20, y: 20 }, triangle, dims), true);
  assert.equal(isInsideZone({ x: 80, y: 80 }, triangle, dims), false);
});

test('las divisiones quedan dentro del campo', () => {
  DIVISIONS.forEach((division) =>
    Object.keys(FORMATS).forEach((format) => {
      const { length, width } = FORMATS[format];
      const { xs, ys, labels } = divisionLines(pitch({ format, length, width, division, area: 'full' }));
      assert.ok(xs.every((x) => x > 0 && x < length) && ys.every((y) => y > 0 && y < width), `${division} ${format}`);
      assert.equal(labels.length, division === 'zones18' ? 18 : 0);
    })
  );
  assert.equal(divisionLines(pitch({ division: 'half_spaces', area: 'full' })).ys.length, 4);
  assert.deepEqual(divisionLines(pitch({ division: 'grid', area: 'free', length: 40, width: 20, cols: 4, rows: 2 })), {
    xs: [10, 20, 30],
    ys: [10],
    labels: [],
  });
});

test('girar la cancha y devolverla deja todo como estaba', () => {
  const flat = pitchLayout(pitch({})).dims;
  const up = pitchLayout(pitch({ orientation: 'vertical' })).dims;
  const layers = layersOf({
    tokens: [
      { id: 'a', type: 'player_own', x: 80, y: 30, label: '9', facing: 90 },
      { id: 'b', type: 'ladder', x: 10, y: 20, label: '', rotation: 30 },
      { id: 'c', type: 'player_own', x: 1, y: 2, label: '4' },
    ],
    arrows: [{ id: 'f', type: 'pass', x1: 10, y1: 20, x2: 30, y2: 40, cx: 5, cy: 6 }],
    zones: [
      { id: 'r', type: 'zone_rect', x: 10, y: 20, w: 30, h: 40 },
      { id: 'o', type: 'zone_circle', x: 50, y: 40, r: 10 },
      { id: 'p', type: 'zone_polygon', x: 1, y: 2, points: [{ x: 1, y: 2 }, { x: 3, y: 4 }, { x: 5, y: 9 }] },
    ],
    drawings: [{ id: 'd', color: '#000', points: [{ x: 1, y: 2 }, { x: 3, y: 4 }] }],
  });
  const turned = turnDrawing(layers, true, flat, up);
  // hacia la derecha pasa a ser hacia arriba
  assert.deepEqual([turned.tokens[0].x, turned.tokens[0].y, turned.tokens[0].facing], [30, 20, 0]);
  assert.deepEqual([turned.zones[0].x, turned.zones[0].y, turned.zones[0].w, turned.zones[0].h], [20, 60, 40, 30]);
  assert.equal('rotation' in turned.tokens[2], false);
  assert.deepEqual(turnDrawing(turned, false, up, flat), layers);
});
