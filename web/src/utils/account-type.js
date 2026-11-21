// ----------------------------------------------------------------------

// Pure helpers behind `useAccountType`; kept apart so they can be unit tested without React.

// Type of the user's active account ('club' | 'tournament'). A missing setting means
// 'club', matching the API's ClubAccountChecker and the nav filtering.
export function getAccountType(user) {
  return user?.accounts?.[user?.activeAccountId]?.settings?.account_type ?? 'club';
}

// Bank accounts are club-only (the API answers 403 in tournament accounts).
export function accountTypeUsesBankAccounts(accountType) {
  return accountType === 'club';
}
