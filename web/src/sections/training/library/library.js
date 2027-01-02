/* eslint-disable import/extensions */
// La biblioteca de tareas: buscar, filtrar y pasar de tarea a ejercicio y al revés. Funciones puras.
import { isPlaying } from '../board/config.js';
import { readDiagram } from '../diagram-schema.js';

// Las mismas listas que valida la API (api/schemas/training_tasks.py).
export const MOMENTS = ['attack', 'to_defense', 'defense', 'to_attack', 'set_piece'];
export const KINDS = [
  'warmup',
  'technique',
  'possession',
  'small_sided',
  'situation',
  'finishing',
  'set_piece',
  'physical',
];
export const PHYSICAL = ['activation', 'strength', 'endurance', 'speed', 'technical', 'recovery'];
export const AGE_GROUPS = ['u8', 'u10', 'u12', 'u14', 'u16', 'u18', 'senior'];
export const DURATIONS = [10, 15, 20, 30];
export const SPACES = [15, 25, 40, 60];

export const EMPTY_FILTERS = {
  text: '',
  moment: '',
  kind: '',
  physical: '',
  ageGroup: '',
  players: '',
  minutes: '',
  space: '',
};

// Lo que suele trabajar cada tipo de ejercicio. El entrenador lo puede cambiar en su sesión.
const CONTENT_OF = {
  technique: 'technical',
  possession: 'tactical',
  small_sided: 'tactical',
  situation: 'tactical',
  finishing: 'technical',
  set_piece: 'set_pieces',
  physical: 'physical',
};

const plain = (text) =>
  (text || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();

// Una tarea sin ese dato no se descarta por jugadores, tiempo ni espacio: nadie dijo que no sirva.
export function filterTasks(tasks, filters) {
  const words = plain(filters.text).split(/\s+/).filter(Boolean);
  const players = Number(filters.players);
  const minutes = Number(filters.minutes);
  const space = Number(filters.space);
  return tasks.filter((task) => {
    const text = plain([task.name, task.principle, task.instructions].join(' '));
    return (
      words.every((word) => text.includes(word)) &&
      ['moment', 'kind', 'physical'].every((key) => !filters[key] || task[key] === filters[key]) &&
      (!filters.ageGroup || !task.ageGroups?.length || task.ageGroups.includes(filters.ageGroup)) &&
      (!players || ((task.minPlayers || 0) <= players && (task.maxPlayers || Infinity) >= players)) &&
      (!minutes || (task.durationMinutes || 0) <= minutes) &&
      (!space || Math.max(task.length || 0, task.width || 0) <= space)
    );
  });
}

export const playersLabel = ({ minPlayers, maxPlayers }) => [...new Set([minPlayers, maxPlayers].filter(Boolean))].join('–');

// Una copia: cambiar después la biblioteca no cambia la sesión. `labels`: { principle, variants }.
export function taskToExercise(task, id, labels) {
  const parts = [
    task.principle && `${labels.principle}: ${task.principle}`,
    task.instructions,
    task.variants && `${labels.variants}: ${task.variants}`,
  ];
  return {
    id,
    name: task.name,
    durationMinutes: task.durationMinutes || '',
    content: CONTENT_OF[task.kind] || null,
    moment: task.moment || null,
    instructions: parts.filter(Boolean).join('\n\n'),
    diagram: task.diagram ? structuredClone(task.diagram) : null,
  };
}

const INSTRUCTIONS_LIMIT = 3000;

// Lo que se puede saber de un ejercicio de una sesión para guardarlo en la biblioteca.
export function exerciseToTask(exercise) {
  const { pitch, frames } = readDiagram(exercise.diagram);
  const players = frames[0].tokens.filter(isPlaying).length;
  const measured = exercise.diagram && pitch?.area === 'free';
  return {
    name: exercise.name.trim(),
    durationMinutes: Number(exercise.durationMinutes) || 0,
    instructions: (exercise.instructions || '').slice(0, INSTRUCTIONS_LIMIT),
    diagram: exercise.diagram || null,
    ...(players > 0 && { minPlayers: Math.min(players, 50), maxPlayers: Math.min(players, 50) }),
    ...(measured && { length: Math.round(pitch.length), width: Math.round(pitch.width) }),
  };
}

// Lo que cada quien puede hacer con una tarea. La API aplica las mismas reglas.
export function getTaskAccess(task, { userId, reviewer }) {
  const template = task?.share === 'template';
  const mine = !!task && !template && task.createdBy === userId;
  const club = task?.share === 'club';
  return {
    mine,
    canEdit: !!task && !template && (club ? reviewer : mine),
    canPropose: mine && task.share === 'private' && !reviewer,
    canWithdraw: mine && task.share === 'proposed',
    canPublish: !!reviewer && (task?.share === 'proposed' || (mine && task.share === 'private')),
    canReturn: !!reviewer && !mine && task?.share === 'proposed',
    canUnpublish: !!reviewer && club,
  };
}
