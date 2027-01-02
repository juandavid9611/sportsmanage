import { useTranslation } from 'react-i18next';

import Typography from '@mui/material/Typography';

import { fDateRangeShortLabel } from 'src/utils/format-time';

import { commentSeason, useGetSeasonHistory, resolveSeasonComment } from 'src/actions/season-plans';

import { PlanHistory } from '../plan/plan-history';
import { noon, mesocycleName } from './season-options';

// ----------------------------------------------------------------------

// Of the whole season, or only what is about one `mesocycle`.
export function SeasonHistory({ plan, mesocycle, workspaceId }) {
  const { t } = useTranslation();
  const { history, historyError } = useGetSeasonHistory(workspaceId, plan.id);

  // An answer belongs where the comment it answers is.
  const about = Object.fromEntries(history.map((row) => [row.id, row.mesocycleId]));
  const rows = mesocycle
    ? history.filter((row) => (row.replyTo ? about[row.replyTo] : row.mesocycleId) === mesocycle.id)
    : history;

  return (
    <PlanHistory
      history={rows}
      error={historyError}
      targets={
        mesocycle
          ? undefined
          : plan.mesocycles.map((block) => ({ id: block.id, title: mesocycleName(block, t) }))
      }
      targetOf={(row) => row.mesocycleId}
      wholeLabel={t('season_whole')}
      onSend={({ text, targetId, replyTo }) =>
        commentSeason(
          plan.id,
          { text, replyTo, mesocycleId: replyTo ? undefined : mesocycle?.id || targetId },
          workspaceId
        )
      }
      onResolve={(row) => resolveSeasonComment(plan.id, row.id, !row.resolved, workspaceId)}
      renderSnapshot={(row) => <Snapshot snapshot={row.snapshot} />}
    />
  );
}

// The fields as they are stored.
function Snapshot({ snapshot }) {
  const { t } = useTranslation();
  const range = (block) => fDateRangeShortLabel(noon(block.start_date), noon(block.end_date), true);
  const texts = [
    snapshot.objective,
    typeof snapshot.principles === 'string'
      ? snapshot.principles
      : Object.values(snapshot.principles || {}).join('\n'),
    ...(snapshot.objectives || []).map((item) =>
      [item.text, item.target].filter(Boolean).join(' · ')
    ),
  ].filter((text) => text?.trim());
  return (
    <>
      <Typography variant="subtitle2">{`${snapshot.name} · ${range(snapshot)}`}</Typography>
      {texts.map((text, index) => (
        // eslint-disable-next-line react/no-array-index-key
        <Typography key={index} variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>
          {text}
        </Typography>
      ))}
      {snapshot.mesocycles?.map((block) => (
        <Typography
          key={block.id}
          variant="caption"
          component="div"
          sx={{ color: 'text.secondary' }}
        >
          {`${mesocycleName(block, t)} · ${range(block)}`}
        </Typography>
      ))}
    </>
  );
}
