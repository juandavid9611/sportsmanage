import { useTranslation } from 'react-i18next';

import Typography from '@mui/material/Typography';

import { fDate } from 'src/utils/format-time';

import { commentWeek, useGetWeekHistory, resolveWeekComment } from 'src/actions/microcycles';

import { PlanHistory } from '../plan/plan-history';

// ----------------------------------------------------------------------

export function WeekHistory({ week, workspaceId }) {
  const { t } = useTranslation();
  const { history, historyError } = useGetWeekHistory(workspaceId, week.id);
  return (
    <PlanHistory
      history={history}
      error={historyError}
      targets={week.sessions}
      targetOf={(row) => row.sessionId}
      wholeLabel={t('training_week_whole')}
      onSend={({ text, targetId, replyTo }) => commentWeek(week.id, { text, sessionId: targetId, replyTo }, workspaceId)}
      onResolve={(row) => resolveWeekComment(week.id, row.id, !row.resolved, workspaceId)}
      renderSnapshot={(row) => <Snapshot snapshot={row.snapshot} />}
    />
  );
}

// Texts only, without drawings.
function Snapshot({ snapshot }) {
  return (
    <>
      {snapshot.week.objective && <Typography variant="body2">{snapshot.week.objective}</Typography>}
      {snapshot.sessions.map((session) => (
        <div key={session.id}>
          <Typography variant="subtitle2">{`${fDate(session.date)} · ${session.title}`}</Typography>
          {session.exercises.map((exercise, index) => (
            // eslint-disable-next-line react/no-array-index-key
            <Typography key={index} variant="caption" component="div" sx={{ color: 'text.secondary' }}>
              {[`${exercise.name} (${exercise.duration_minutes || 0} min)`, exercise.instructions]
                .filter(Boolean)
                .join(' — ')}
            </Typography>
          ))}
        </div>
      ))}
    </>
  );
}
