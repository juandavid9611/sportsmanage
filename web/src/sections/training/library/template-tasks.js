/* eslint-disable import/extensions */
// Convierte las tareas de SportsManage (solo datos) en tareas como las de la API. Funciones puras.
import { TEMPLATES } from './templates.js';
import { ZONE_TYPES } from '../board/config.js';
import { DEFAULT_PITCH } from '../board/pitches.js';
import { controlThrough } from '../board/geometry.js';
import { DIAGRAM_SCHEMA_VERSION } from '../diagram-schema.js';

const PEOPLE = { own: 'player_own', rival: 'player_rival', playerC: 'player_c', joker: 'joker' };
const MATERIAL = { cones: 'cone', plates: 'plate', miniGoals: 'mini_goal', goals: 'goal_f7' };
const LETTER = { joker: 'C' };

export function templateDiagram({ id, board, space, area = 'free' }) {
  const [length, width] = space;
  // En un tercio de cancha todo se ve más lejos: con las fichas de siempre quedarían unas encima de otras.
  const scale = area === 'free' ? undefined : 0.65;
  const tokens = [];
  const add = (type, [x, y, rotation], label = '') =>
    tokens.push({ id: `${id}-t${tokens.length}`, type, x, y, label, ...(rotation && { rotation }), ...(scale && { scale }) });

  Object.entries(MATERIAL).forEach(([key, type]) => (board[key] || []).forEach((spot) => add(type, spot)));
  Object.entries(PEOPLE).forEach(([key, type]) =>
    (board[key] || []).forEach((spot, i) => add(type, spot, LETTER[key] || String(i + 1)))
  );
  (board.gk || []).forEach((spot) => add('goalkeeper', spot, 'GK'));
  (board.rivalGk || []).forEach((spot) => add('player_rival', spot, 'GK'));
  if (board.ball) add('ball', board.ball);

  const arrows = (board.arrows || []).map(([type, [x1, y1], [x2, y2], bend], i) => {
    const arrow = { id: `${id}-a${i}`, type, x1, y1, x2, y2 };
    return bend ? { ...arrow, ...controlThrough(arrow, { x: bend[0], y: bend[1] }) } : arrow;
  });
  const zones = (board.zones || []).map(([x, y, w, h, color], i) => ({
    id: `${id}-z${i}`,
    type: ZONE_TYPES[0].type,
    x,
    y,
    w,
    h,
    color,
    style: 'solid',
  }));

  const layers = { tokens, arrows, zones, drawings: [] };
  return {
    schemaVersion: DIAGRAM_SCHEMA_VERSION,
    pitchMode: 'half',
    // Un tercio de cancha se dibuja con sus líneas y sus medidas de siempre.
    pitch: { ...DEFAULT_PITCH, area, ...(area === 'free' && { length, width }) },
    frames: [{ id: `${id}-f`, ...layers }],
    activeFrameId: `${id}-f`,
    ...layers,
  };
}

// `pending`: también las que faltan por validar.
export function templateTasks(language, pending) {
  const lang = language?.startsWith('en') ? 'en' : 'es';
  return TEMPLATES.filter((template) => pending || template.validated).map((template) => ({
    id: template.id,
    ...template[lang],
    kind: template.kind,
    moment: template.moment,
    physical: template.physical,
    ageGroups: template.ageGroups,
    minPlayers: template.players[0],
    maxPlayers: template.players[1],
    length: template.space[0],
    width: template.space[1],
    durationMinutes: template.minutes,
    share: 'template',
    validated: template.validated,
    hasDiagram: true,
    diagram: templateDiagram(template),
  }));
}
