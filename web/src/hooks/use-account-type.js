import { getAccountType } from 'src/utils/account-type';

import { useAuthContext } from 'src/auth/hooks';

// ----------------------------------------------------------------------

// Active account's type ('club' | 'tournament'); see getAccountType.
export function useAccountType() {
  const { user } = useAuthContext();
  return getAccountType(user);
}
