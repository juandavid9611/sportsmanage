import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM necesita la extensión (este archivo corre con `node --test`, no con Vite).
/* eslint-disable import/extensions */
import { TEMPLATES } from './templates.js';
import { readDiagram } from '../diagram-schema.js';
import { templateTasks } from './template-tasks.js';
import { ARROW_MAP, TOKEN_MAP, isPlaying } from '../board/config.js';
import {
  KINDS,
  MOMENTS,
  PHYSICAL,
  AGE_GROUPS,
  filterTasks,
  playersLabel,
  EMPTY_FILTERS,
  getTaskAccess,
  taskToExercise,
  exerciseToTask,
} from './library.js';

const TASKS = templateTasks('es', true);
const inside = (value) => value >= 0 && value <= 100;

test('son 20 tareas distintas y ninguna se publica sin validar', () => {
  assert.equal(TASKS.length, 20);
  assert.equal(new Set(TASKS.map((task) => task.id)).size, 20);
  assert.equal(new Set(TASKS.map((task) => task.name)).size, 20);
  assert.equal(templateTasks('es', false).length, TEMPLATES.filter((template) => template.validated).length);
});

test('cada tarea está completa en los dos idiomas y cabe en la API', () => {
  TEMPLATES.forEach((template) =>
    ['es', 'en'].forEach((lang) => {
      const { name, principle, instructions, variants } = template[lang];
      assert.ok(name && principle && instructions && variants, `${template.id} ${lang}`);
      assert.ok(name.length <= 200 && principle.length <= 200 && instructions.length <= 3000 && variants.length <= 1500);
    })
  );
  assert.notEqual(templateTasks('en-US', true)[0].name, TASKS[0].name);
  TASKS.forEach((task) => {
    assert.ok(KINDS.includes(task.kind) && PHYSICAL.includes(task.physical), task.id);
    assert.ok(task.moment === null || MOMENTS.includes(task.moment), task.id);
    assert.ok(task.ageGroups.every((group) => AGE_GROUPS.includes(group)), task.id);
  });
});

test('el dibujo de cada tarea coincide con lo que dice el texto', () => {
  TASKS.forEach((task) => {
    const { frames, pitch } = readDiagram(task.diagram);
    const [{ tokens, arrows, zones }] = frames;
    const players = tokens.filter(isPlaying).length;
    assert.ok(players >= task.minPlayers && players <= task.maxPlayers, `${task.id}: ${players} jugadores`);
    assert.ok(tokens.every((item) => TOKEN_MAP[item.type] && inside(item.x) && inside(item.y)), task.id);
    assert.ok(arrows.every((item) => ARROW_MAP[item.type] && [item.x1, item.y1, item.x2, item.y2].every(inside)), task.id);
    assert.ok(zones.every((zone) => inside(zone.x + zone.w) && inside(zone.y + zone.h) && zone.color), task.id);
    if (pitch.area === 'free') assert.deepEqual([pitch.length, pitch.width], [task.length, task.width]);
  });
});

test('busca sin tildes y filtra por jugadores, tiempo y espacio', () => {
  const ids = (filters) => filterTasks(TASKS, { ...EMPTY_FILTERS, ...filters }).map((task) => task.id);
  assert.equal(ids({}).length, 20);
  assert.deepEqual(ids({ text: 'corner ALTURAS' }), ['sm-17']);
  assert.deepEqual(ids({ players: '7' }), ['sm-06', 'sm-10', 'sm-12', 'sm-13', 'sm-14', 'sm-20']);
  assert.ok(ids({ space: '15' }).every((id) => ['sm-03', 'sm-14'].includes(id)));
  assert.ok(ids({ minutes: '10', kind: 'warmup' }).length === 2);
  assert.equal(filterTasks([{ name: 'Sin datos' }], { ...EMPTY_FILTERS, players: '9', ageGroup: 'u8' }).length, 1);
  assert.deepEqual([playersLabel({ minPlayers: 6, maxPlayers: 6 }), playersLabel({ minPlayers: 6, maxPlayers: 8 })], ['6', '6–8']);
});

test('usar una tarea deja una copia que no toca la biblioteca', () => {
  const exercise = taskToExercise(TASKS[2], 'nuevo', { principle: 'Principio', variants: 'Variantes' });
  assert.equal(exercise.id, 'nuevo');
  assert.match(exercise.instructions, /^Principio: .*\n\nCuatro por fuera[\s\S]*Variantes: /);
  assert.ok(exercise.instructions.length <= 5000);
  exercise.diagram.tokens[0].x = -1;
  assert.notEqual(TASKS[2].diagram.tokens[0].x, -1);
  const back = exerciseToTask(exercise);
  assert.deepEqual([back.minPlayers, back.length, back.width], [6, 10, 10]);
  assert.deepEqual(exerciseToTask({ name: ' A ', diagram: null }), {
    name: 'A',
    durationMinutes: 0,
    instructions: '',
    diagram: null,
  });
});

test('lo que puede hacer cada quien', () => {
  const allowed = (share, who) =>
    Object.entries(getTaskAccess({ share, createdBy: 'ana' }, who))
      .filter(([key, value]) => value && key !== 'mine')
      .map(([key]) => key);
  const ana = { userId: 'ana', reviewer: false };
  const other = { userId: 'luis', reviewer: false };
  const admin = { userId: 'jefe', reviewer: true };
  assert.deepEqual(allowed('private', ana), ['canEdit', 'canPropose']);
  assert.deepEqual(allowed('proposed', ana), ['canEdit', 'canWithdraw']);
  assert.deepEqual(allowed('club', ana), []);
  assert.deepEqual(allowed('club', other), []);
  assert.deepEqual(allowed('proposed', admin), ['canPublish', 'canReturn']);
  assert.deepEqual(allowed('club', admin), ['canEdit', 'canUnpublish']);
  assert.deepEqual(allowed('private', { userId: 'ana', reviewer: true }), ['canEdit', 'canPublish']);
  assert.deepEqual(allowed('template', admin), []);
});
