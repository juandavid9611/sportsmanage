/* eslint-disable import/extensions */
import { isTrainingStaff, isTrainingReviewer } from '../utils/training-session-access.js';

// Filtra el menú por tipo de cuenta, rol y permisos, y quita lo que queda vacío
// (un pilar sin ítems o un padre sin hijos no debe mostrarse). Sin alias de rutas,
// para poder probarlo con `node --test`.

// `planning`: para quién es un ítem de Planificación, según su rol en la categoría elegida.
const PLANNING = {
  staff: isTrainingStaff,
  reviewer: isTrainingReviewer,
  player: (role) => !!role && !isTrainingStaff(role),
};

const isVisible = (item, { accountType, isFinanceAdmin, role, workspaceRole }) => {
  if (item.planning && !PLANNING[item.planning](workspaceRole)) return false;
  if (accountType === 'tournament' && item.clubOnly) return false;
  if (accountType !== 'tournament' && item.tournamentOnly) return false;
  if (item.financeAdmin && !isFinanceAdmin) return false;
  if (item.roles && role && !item.roles.includes(role)) return false;
  return true;
};

function filterItems(items, ctx) {
  return items
    .filter((item) => isVisible(item, ctx))
    .map((item) => (item.children ? { ...item, children: filterItems(item.children, ctx) } : item))
    .filter((item) => !item.children || item.children.length > 0);
}

export function filterNav(navGroups, ctx) {
  return navGroups
    .map((group) => ({ ...group, items: filterItems(group.items, ctx) }))
    .filter((group) => group.items.length > 0);
}
