import { isTrainingReviewer } from 'src/utils/training-session-access';

import { useWorkspace } from 'src/workspace/workspace-provider';

import { Label } from 'src/components/label';

import { usePendingReviews } from './use-pending-reviews';

// ----------------------------------------------------------------------

// How many things wait for my review, for the menu. Nothing for who does not review.
export function PendingBadge() {
  const { workspaceRole } = useWorkspace();
  return isTrainingReviewer(workspaceRole) ? <Count /> : null;
}

function Count() {
  const { pending } = usePendingReviews();
  return pending.length > 0 ? (
    <Label color="error" variant="filled">
      {pending.length}
    </Label>
  ) : null;
}
