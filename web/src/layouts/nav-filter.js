// Today's nav filter by account type (pure, `node --test`). Moved here unchanged from
// layouts/dashboard/layout.jsx so the tournament-account nav can be pinned by a test (nav-filter.test.js):
// drops `clubOnly` items on tournament accounts, `tournamentOnly` items on club accounts and `financeAdmin`
// items when the user is not a finance admin. The `roles` check stays at render time (nav-list.jsx).

export function filterNavByAccountType(navGroups, accountType, isFinanceAdmin) {
  return navGroups.map((group) => ({
    ...group,
    items: group.items.filter((item) => {
      if (accountType === 'tournament' && item.clubOnly) return false;
      if (item.financeAdmin && !isFinanceAdmin) return false;
      if (accountType !== 'tournament' && item.tournamentOnly) return false;
      return true;
    }),
  }));
}
