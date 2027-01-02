import test from 'node:test';
import assert from 'node:assert/strict';

// eslint-disable-next-line import/extensions
import { fitDay, textOn, clubColor, drawnFrames, DEFAULT_COLOR, exportFileName } from './training-pdf.js';

const session = (count) => ({
  exercises: Array.from({ length: count }, (_, i) => ({ name: `Ejercicio ${i + 1}` })),
});

test('usa el color del club solo si es válido', () => {
  assert.equal(clubColor({ primary_color: '#aa0011' }), '#aa0011');
  assert.equal(clubColor({ primary_color: 'rojo' }), DEFAULT_COLOR);
  assert.equal(clubColor(undefined), DEFAULT_COLOR);
});

test('el texto se lee sobre colores claros y oscuros', () => {
  assert.equal(textOn('#FFEB3B'), '#1C252E');
  assert.equal(textOn('#FFFFFF'), '#1C252E');
  assert.equal(textOn('#0B1F3A'), '#FFFFFF');
  assert.equal(textOn(DEFAULT_COLOR), '#FFFFFF');
});

test('el nombre del archivo no lleva espacios ni signos prohibidos', () => {
  assert.equal(exportFileName('Fuerza 4/5: día 1', 'sesion'), 'Fuerza_4_5_día_1.pdf');
  assert.equal(exportFileName('  ', 'sesion'), 'sesion.pdf');
});

test('muestra todo cuando cabe', () => {
  const { items, hidden } = fitDay([session(5)], 20);
  assert.equal(hidden, 0);
  assert.equal(items[0].exercises.length, 5);
  assert.equal(items[0].hidden, 0);
});

test('nunca pasa de las filas disponibles y dice cuánto falta', () => {
  [1, 2, 3, 6].forEach((count) =>
    [4, 9, 14, 20].forEach((rows) =>
      [0, 1, 4, 30].forEach((size) => {
        const { items, hidden } = fitDay(Array.from({ length: count }, () => session(size)), rows);
        const used = items.reduce((sum, item) => sum + 3 + item.exercises.length + (item.hidden ? 1 : 0), 0);
        assert.ok(used <= rows, `${count} sesiones de ${size} en ${rows} filas usan ${used}`);
        assert.equal(items.length + hidden, count);
        items.forEach((item) => assert.equal(item.exercises.length + item.hidden, size));
      })
    )
  );
});

test('un día sin sesiones queda vacío', () => {
  assert.deepEqual(fitDay([], 10), { items: [], hidden: 0 });
});

test('omite los pasos sin dibujo', () => {
  const frames = [{ id: 'a', tokens: [] }, { id: 'b', tokens: [{}] }, { id: 'c', arrows: [{}] }];
  assert.deepEqual(drawnFrames(frames).map((frame) => frame.id), ['b', 'c']);
});
