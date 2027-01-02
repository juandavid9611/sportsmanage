import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';

import { sessionMinutes } from 'src/utils/training-week';
import { isDue, realLoad, effortLevel, plannedLoad } from 'src/utils/training-load';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';

import { OUTCOME_COLOR } from '../week/week-options';
import { SessionResultDialog } from './session-result-dialog';

// ----------------------------------------------------------------------

// What was planned and what was really trained. Only for the staff.
export function SessionResultCard({ session, canRecord, simple, workspaceId }) {
  const { t } = useTranslation();
  const [recording, setRecording] = useState(false);
  const { result, expectedRpe } = session;
  const due = isDue(session);
  const trained = result && result.outcome !== 'not_done';

  const effort = (value) => (value === null || value === undefined ? '—' : t(`training_effort_${effortLevel(value)}`));
  const number = (value) => (value === null ? '—' : value);
  const rows = [
    ['training_result_row_minutes', sessionMinutes(session) || '—', trained ? result.minutes : '—'],
    ...(simple
      ? []
      : [
          ['training_result_row_effort', effort(expectedRpe), trained ? effort(result.rpe) : '—'],
          ['training_result_row_load', number(plannedLoad(session)), number(realLoad(session))],
        ]),
  ];

  return (
    <Card sx={{ p: 3 }}>
      <Stack direction="row" alignItems="center" useFlexGap spacing={1.5} sx={{ mb: 2, flexWrap: 'wrap' }}>
        <Typography variant="h6">{t('training_result_heading')}</Typography>
        {result && <Label color={OUTCOME_COLOR[result.outcome]}>{t(`training_result_${result.outcome}`)}</Label>}
        <Box sx={{ flexGrow: 1 }} />
        {canRecord && due && (
          <Button
            variant={result ? 'soft' : 'contained'}
            color={result ? 'inherit' : 'primary'}
            startIcon={<Iconify icon={result ? 'solar:pen-bold' : 'solar:clipboard-check-bold'} />}
            onClick={() => setRecording(true)}
          >
            {t(result ? 'training_result_edit' : 'training_result_record')}
          </Button>
        )}
      </Stack>

      <Box
        sx={{ maxWidth: 560, display: 'grid', rowGap: 1, columnGap: 2, typography: 'body2', gridTemplateColumns: '1fr 1fr 1fr' }}
      >
        <span />
        <Typography variant="caption" sx={{ color: 'text.secondary' }}>
          {t('training_load_planned')}
        </Typography>
        <Typography variant="caption" sx={{ color: 'text.secondary' }}>
          {t('training_load_real')}
        </Typography>
        {rows.map(([label, planned, real]) => (
          <Box key={label} sx={{ display: 'contents' }}>
            <Box sx={{ color: 'text.secondary' }}>{t(label)}</Box>
            <Box>{planned}</Box>
            <Box sx={{ fontWeight: 'fontWeightSemiBold' }}>{real}</Box>
          </Box>
        ))}
      </Box>

      {result?.notes && (
        <Typography variant="body2" sx={{ mt: 2, whiteSpace: 'pre-wrap' }}>
          {result.notes}
        </Typography>
      )}
      {!result && (
        <Typography variant="body2" sx={{ mt: 2, color: 'text.secondary' }}>
          {t(due ? 'training_result_pending' : 'training_result_not_yet')}
        </Typography>
      )}

      {recording && (
        <SessionResultDialog
          session={session}
          simple={simple}
          workspaceId={workspaceId}
          onClose={() => setRecording(false)}
        />
      )}
    </Card>
  );
}
