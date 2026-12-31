import { Label } from 'src/components/label';

import { usePendingReviews } from './use-pending-reviews';

// ----------------------------------------------------------------------

// How many things wait for my review, next to its item of the menu.
export function PendingBadge() {
  const { pending } = usePendingReviews();
  return pending.length > 0 ? (
    <Label color="error" variant="filled">
      {pending.length}
    </Label>
  ) : null;
}
