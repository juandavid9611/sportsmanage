import { useGetUsers } from 'src/actions/user';
import { useWorkspace } from 'src/workspace/workspace-provider';

import { useAuthContext } from 'src/auth/hooks';

// ----------------------------------------------------------------------

// The name of who planned something. Without `authorId` it is new, so it is being planned by whoever is looking at it;
// `null` is something nobody in the club planned, like the SportsManage templates.
export function useAuthorName(authorId) {
  const { user } = useAuthContext();
  const { selectedWorkspace } = useWorkspace();
  const { users } = useGetUsers(selectedWorkspace);
  if (authorId === undefined || authorId === user?.id) return user?.displayName || '';
  return users.find((item) => item.id === authorId)?.name || '';
}
