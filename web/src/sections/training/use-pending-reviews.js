import { useMemo } from 'react';

import { addDays, mondayOf, localDay } from 'src/utils/training-week';

import { useGetWeekInbox } from 'src/actions/microcycles';
import { useGetSeasonInbox } from 'src/actions/season-plans';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetTrainingSessions, useGetTrainingSettings } from 'src/actions/training-sessions';

import { useAuthContext } from 'src/auth/hooks';

// ----------------------------------------------------------------------

const WEEKS_AROUND = 8;

// Everything that waits for my review: seasons, mesocycles and weeks of every category I review, and the sessions
// that go alone, of the selected one. Oldest first. Only for reviewers: the API refuses the others.
export function usePendingReviews() {
  const { user } = useAuthContext();
  const { selectedWorkspace } = useWorkspace();
  const workspaceId = selectedWorkspace?.id;
  const monday = mondayOf(localDay(Date.now()));

  const { settings } = useGetTrainingSettings(selectedWorkspace, true);
  const { seasonInbox, seasonInboxError } = useGetSeasonInbox(workspaceId);
  const { inbox, inboxLoading, inboxError } = useGetWeekInbox(
    workspaceId,
    addDays(monday, -7 * WEEKS_AROUND),
    addDays(monday, 7 * WEEKS_AROUND + 6)
  );
  const { sessions, sessionsError } = useGetTrainingSessions(selectedWorkspace);

  return useMemo(() => {
    const rows = [
      ...seasonInbox.map((row) => ({
        ...row,
        id: row.mesocycleId || row.planId,
        kind: row.mesocycleId ? 'mesocycle' : 'season',
      })),
      ...inbox
        .filter((row) => row.state === 'sent')
        .map(({ week, ...row }) => ({ ...row, id: week.id, kind: 'week', week, submittedAt: week.submittedAt })),
      ...sessions
        .filter((session) => session.status === 'sent' && !session.microcycleId)
        .map((session) => ({ id: session.id, kind: 'session', session, coachId: session.createdBy, workspaceId })),
    ];
    return {
      // What I wrote is reviewed by somebody else, unless the club allows it.
      pending: rows
        .filter((row) => settings.selfReviewEnabled || row.coachId !== user?.id)
        .sort((a, b) => (a.submittedAt || '9').localeCompare(b.submittedAt || '9')),
      pendingLoading: inboxLoading,
      pendingError: seasonInboxError || inboxError || sessionsError,
    };
  }, [
    inbox,
    inboxError,
    inboxLoading,
    seasonInbox,
    seasonInboxError,
    sessions,
    sessionsError,
    settings.selfReviewEnabled,
    user?.id,
    workspaceId,
  ]);
}
