// Filtra el menú por tipo de cuenta, rol y permisos, y quita lo que queda vacío
// (un pilar sin ítems o un padre sin hijos no debe mostrarse). Sin dependencias,
// para poder probarlo con `node --test`.

const isVisible = (item, { accountType, isFinanceAdmin, role }) => {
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

export function filterNav(navGroups, { accountType, isFinanceAdmin, role }) {
  return navGroups
    .map((group) => ({ ...group, items: filterItems(group.items, { accountType, isFinanceAdmin, role }) }))
    .filter((group) => group.items.length > 0);
}
