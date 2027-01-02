import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM necesita la extensión (este archivo corre con `node --test`, no con Vite).
/* eslint-disable import/extensions */
import { readDiagram, writeDiagram, isNewerDiagram } from './diagram-schema.js';

// Ejemplos fijos de lo que ya está guardado. No cambiarlos: son el contrato con los diagramas viejos.
const TOKEN = { id: 't1', type: 'player_own', x: 20.5, y: 40, label: '1', scale: 1.2, rotation: 90, futuro: 'x' };
const ARROW = { id: 'a1', type: 'arrow_pass', x1: 1, y1: 2, x2: 3, y2: 4 };
const ZONE = { id: 'z1', type: 'zone_rect', x: 5, y: 5, w: 20, h: 10, color: '#ab47bc', style: 'hatch' };
const DRAWING = { id: 'd1', color: '#212121', points: [{ x: 1, y: 1 }, { x: 2, y: 2 }] };
const LAYERS = { tokens: [TOKEN], arrows: [ARROW], zones: [ZONE], drawings: [DRAWING] };

const SINGLE = { pitchMode: 'full', ...LAYERS };
const BEFORE_DRAWINGS = { pitchMode: 'half', tokens: [TOKEN], arrows: [], zones: [] };
const SEQUENCE = {
  pitchMode: 'half',
  activeFrameId: 'f2',
  frames: [
    { id: 'f1', ...LAYERS },
    { id: 'f2', ...LAYERS, tokens: [{ ...TOKEN, x: 60 }], nota: 'dato de otra versión' },
  ],
};

test('un dibujo único se abre como un paso, igual', () => {
  const read = readDiagram(SINGLE);
  assert.equal(read.pitchMode, 'full');
  assert.deepEqual(read.frames, [{ id: 'legacy-frame', ...LAYERS }]);
  assert.equal(read.activeFrameId, 'legacy-frame');
});

test('un dibujo anterior a los trazos a mano y uno vacío también se abren', () => {
  assert.deepEqual(readDiagram(BEFORE_DRAWINGS).frames[0].drawings, []);
  [null, undefined, {}].forEach((empty) => {
    const read = readDiagram(empty);
    assert.equal(read.pitchMode, 'half');
    assert.deepEqual(read.frames[0].tokens, []);
  });
});

test('una secuencia conserva sus pasos y el paso activo', () => {
  const read = readDiagram(SEQUENCE);
  assert.deepEqual(read.frames, SEQUENCE.frames);
  assert.equal(read.activeFrameId, 'f2');
  assert.equal(readDiagram({ ...SEQUENCE, activeFrameId: 'borrado' }).activeFrameId, 'f1');
});

test('guardar y volver a abrir no pierde nada, tampoco lo desconocido', () => {
  [SINGLE, BEFORE_DRAWINGS, SEQUENCE].forEach((old) => {
    const withExtra = { ...old, campoNuevo: { a: 1 } };
    const read = readDiagram(withExtra);
    const saved = writeDiagram(read);
    assert.equal(saved.schemaVersion, 2);
    assert.equal('pitch' in saved, false);
    assert.deepEqual(saved.campoNuevo, { a: 1 });
    assert.deepEqual(readDiagram(saved), read);
  });
});

test('un solo paso lo puede abrir la app vieja; varios no se guardan dos veces', () => {
  const single = writeDiagram(readDiagram(SINGLE));
  assert.deepEqual({ tokens: single.tokens, zones: single.zones }, { tokens: [TOKEN], zones: [ZONE] });
  assert.equal('tokens' in writeDiagram(readDiagram(SEQUENCE)), false);
});

test('reconoce un diagrama de una versión más nueva', () => {
  assert.equal(isNewerDiagram({ schemaVersion: 3 }), true);
  assert.equal(isNewerDiagram({ schemaVersion: 2 }), false);
  assert.equal(isNewerDiagram(SINGLE), false);
  assert.equal(isNewerDiagram(null), false);
});

test('un ejercicio sin dibujo empieza con la cancha nueva; uno viejo conserva la suya', () => {
  assert.equal(readDiagram(null).pitch.format, 'f11');
  assert.equal(readDiagram({}).pitch.area, 'half_right');
  [SINGLE, BEFORE_DRAWINGS, SEQUENCE].forEach((old) => assert.equal(readDiagram(old).pitch, null));
  const saved = writeDiagram({ ...readDiagram(SINGLE), pitch: { ...readDiagram(null).pitch, area: 'free', length: 30 } });
  assert.deepEqual([saved.pitch.area, saved.pitch.length], ['free', 30]);
  assert.deepEqual(readDiagram(saved).pitch, saved.pitch);
});
