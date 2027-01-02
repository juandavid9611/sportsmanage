import { fDateRangeShortLabel } from 'src/utils/format-time';

// ----------------------------------------------------------------------

// Values the API accepts; their texts are `season_period_*`, `season_mesocycle_*`, `season_dimension_*`...
export const PERIOD_TYPES = ['general', 'specific', 'competitive', 'transition'];
export const MESOCYCLE_TYPES = [
  'introductory',
  'development',
  'precompetitive',
  'competitive',
  'recovery',
];
export const STAGES = ['initiation', 'formation', 'performance'];
export const DIMENSIONS = ['tactical', 'technical', 'physical', 'psychological', 'social'];
export const MOMENTS = [
  'attack',
  'toDefense',
  'defense',
  'toAttack',
  'setPieceFor',
  'setPieceAgainst',
];

// A color of the theme for each kind of block.
export const BLOCK_COLOR = {
  general: 'info',
  specific: 'warning',
  transition: 'success',
  introductory: 'info',
  development: 'primary',
  precompetitive: 'warning',
  competitive: 'error',
  recovery: 'success',
};

export const noon = (day) => `${day}T12:00:00`;

export const blockRange = (block) =>
  fDateRangeShortLabel(noon(block.startDate), noon(block.endDate), true);

export const mesocycleName = (block, t) =>
  block.name?.trim() || t(`season_mesocycle_${block.type}`);

// What is edited of a season; each mesocycle keeps the rest of its data, which the API ignores here.
export const seasonForm = (plan) => ({
  name: plan.name,
  startDate: plan.startDate,
  endDate: plan.endDate,
  stage: plan.stage,
  trainingDays: plan.trainingDays,
  system: plan.system,
  alternateSystem: plan.alternateSystem,
  principles: plan.principles,
  objectives: plan.objectives,
  diagnosis: plan.diagnosis,
  evaluationDates: plan.evaluationDates,
  periods: plan.periods,
  mesocycles: plan.mesocycles,
});
