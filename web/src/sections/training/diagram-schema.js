// Lee y escribe el formato guardado de un diagrama. Sin dependencias, para probarlo con `node --test`.
//
// Formatos que existen:
// - Sin `schemaVersion`, sin `frames`: un solo dibujo ({ pitchMode, tokens, arrows, zones, drawings }).
// - Sin `schemaVersion`, con `frames`: una secuencia de pasos.
// - `schemaVersion: 1`: igual que los anteriores, con la versión escrita.
//
// Todo dato que este lector no conoce se conserva al guardar.

export const DIAGRAM_SCHEMA_VERSION = 1;

const LEGACY_FRAME_ID = 'legacy-frame';
const LAYERS = ['tokens', 'arrows', 'zones', 'drawings'];

const layersOf = (source) => Object.fromEntries(LAYERS.map((key) => [key, source?.[key] || []]));

// Un diagrama guardado por una versión más nueva de la app: abrirlo aquí podría dañarlo.
export function isNewerDiagram(diagram) {
  return Number(diagram?.schemaVersion) > DIAGRAM_SCHEMA_VERSION;
}

// Un dibujo único se lee como una secuencia de un paso con id fijo, así nada cambia hasta que se agrega otro.
export function readDiagram(diagram) {
  const { schemaVersion, pitchMode, frames, activeFrameId, tokens, arrows, zones, drawings, ...extra } =
    diagram || {};
  const mode = pitchMode || 'half';

  if (Array.isArray(frames) && frames.length) {
    const active = frames.some((frame) => frame.id === activeFrameId) ? activeFrameId : frames[0].id;
    return { pitchMode: mode, frames, activeFrameId: active, extra };
  }
  const frame = { id: LEGACY_FRAME_ID, ...layersOf({ tokens, arrows, zones, drawings }) };
  return { pitchMode: mode, frames: [frame], activeFrameId: frame.id, extra };
}

// Con un solo paso se repiten las capas arriba, para que una versión vieja de la app también lo abra.
// Con varios no, para no guardar dos veces el paso activo.
export function writeDiagram({ pitchMode, frames, activeFrameId, extra }) {
  const active = frames.find((frame) => frame.id === activeFrameId) || frames[0];
  return {
    ...extra,
    schemaVersion: DIAGRAM_SCHEMA_VERSION,
    pitchMode,
    frames,
    activeFrameId,
    ...(frames.length <= 1 && layersOf(active)),
  };
}
