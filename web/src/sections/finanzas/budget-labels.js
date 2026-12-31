import { PLAYER_CHARGES } from './budget-logic';
import { UNASSIGNED_COST } from './finance-tournament-logic';

// ----------------------------------------------------------------------
// Íconos, colores y nombres del presupuesto.

// Validados para daltonismo en claro y oscuro, en el orden de la barra de reparto.
export const BLOCK_COLORS = {
  operation: '#0C68E9',
  gear: '#B76E00',
  competition: '#8E33FF',
  admin: '#00A2BF',
};

const CATEGORY_ICONS = {
  Cancha: 'solar:football-bold-duotone',
  Entrenador: 'solar:whistle-bold-duotone',
  Arbitraje: 'solar:flag-bold-duotone',
  Transporte: 'solar:bus-bold-duotone',
  Torneos: 'solar:cup-star-bold-duotone',
  Multas: 'solar:danger-triangle-bold-duotone',
  Indumentaria: 'solar:t-shirt-bold-duotone',
  Servicios: 'solar:settings-bold-duotone',
  [PLAYER_CHARGES]: 'solar:users-group-rounded-bold-duotone',
  Patrocinio: 'solar:hand-shake-bold-duotone',
  Venta: 'solar:bag-4-bold-duotone',
};

export const categoryIcon = (category) =>
  CATEGORY_ICONS[category] || 'solar:wallet-money-bold-duotone';

export const categoryLabel = (t, category) => {
  if (category === PLAYER_CHARGES) return t('label_budget_player_charges');
  if (category === UNASSIGNED_COST) return t('label_finance_tournament_unassigned');
  return category;
};
