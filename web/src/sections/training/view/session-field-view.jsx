import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, useParams, useNavigate } from 'react-router-dom';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Tooltip from '@mui/material/Tooltip';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import CardActionArea from '@mui/material/CardActionArea';

import { paths } from 'src/routes/paths';

import { isDue } from 'src/utils/training-load';
import { clockText } from 'src/utils/training-timer';
import { isTrainingStaff, getSessionAccess } from 'src/utils/training-session-access';

import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetTrainingSession } from 'src/actions/training-sessions';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';

import { useAuthContext } from 'src/auth/hooks';

import { FieldTimer } from '../field/field-timer';
import { useTrail, sessionTrail } from '../use-trail';
import { FieldDrawing } from '../field/field-drawing';
import { useSimpleStage } from '../load/use-simple-stage';
import { useFieldSession } from '../field/use-field-session';
import { STATUS_COLOR, OUTCOME_COLOR } from '../week/week-options';
import { SessionResultDialog } from '../load/session-result-dialog';

// ----------------------------------------------------------------------

export function SessionFieldView() {
  const { t } = useTranslation();
  const { id } = useParams();
  const navigate = useNavigate();
  const { selectedWorkspace, workspaceRole } = useWorkspace();
  const { session, sessionLoading, sessionError, sessionNotFound } = useGetTrainingSession(selectedWorkspace, id);
  const details = paths.dashboard.trainingSessions.details(id);
  const { trail } = useTrail([...sessionTrail(session, true, t), { name: session?.title, href: details }]);

  // Back to wherever it was opened from.
  const handleClose = () => navigate(trail[trail.length - 1].href, { state: { trail: trail.slice(0, -1) } });

  if (!workspaceRole || sessionLoading) return <LoadingScreen />;
  if (!isTrainingStaff(workspaceRole)) return <Navigate to={details} replace />;
  // With a session already on the screen, losing the signal at the pitch changes nothing.
  if (!session || !session.exercises.length) {
    let message = 'training_field_empty';
    if (!session) message = sessionError && !sessionNotFound ? 'label_session_load_error' : 'label_session_not_found';
    return (
      <DashboardContent>
        <EmptyContent
          filled
          title={t(message)}
          action={
            <Button variant="soft" onClick={handleClose} sx={{ mt: 2 }}>
              {t('training_field_back')}
            </Button>
          }
          sx={{ py: 10 }}
        />
      </DashboardContent>
    );
  }
  return <Field key={session.id} session={session} workspaceId={selectedWorkspace.id} onClose={handleClose} />;
}

// ----------------------------------------------------------------------

function Field({ session, workspaceId, onClose }) {
  const { t } = useTranslation();
  const { user } = useAuthContext();
  const { workspaceRole } = useWorkspace();
  const field = useFieldSession(session);
  const simple = useSimpleStage(workspaceId, session.createdBy, session.date);
  const [recording, setRecording] = useState(false);

  const { rows, index, runningIndex } = field;
  const row = rows[index];
  const finished = index >= rows.length;
  const canRecord = getSessionAccess(session, { role: workspaceRole, userId: user?.id }).canRecord && isDue(session);
  const away = runningIndex >= 0 && runningIndex !== index && rows[runningIndex];
  const nameOf = (item, position) => item.exercise.name?.trim() || `${t('label_exercise')} ${position + 1}`;

  const handleClose = () => {
    field.pause();
    onClose();
  };
  const handleFinish = () => {
    field.pause();
    field.goTo(rows.length);
  };

  const iconButton = (label, icon, onClick) => (
    <Tooltip title={t(label)}>
      <IconButton aria-label={t(label)} onClick={onClick} sx={{ width: 48, height: 48 }}>
        <Iconify icon={icon} width={26} />
      </IconButton>
    </Tooltip>
  );

  return (
    <Dialog fullScreen open onClose={handleClose} onPointerDown={field.unlock} aria-label={t('training_field')}>
      <Stack direction="row" alignItems="center" spacing={0.5} sx={{ px: 1, py: 0.5, borderBottom: 1, borderColor: 'divider' }}>
        {iconButton('training_field_exit', 'mingcute:close-line', handleClose)}
        <Box sx={{ flexGrow: 1, minWidth: 0 }}>
          <Typography variant="subtitle2" noWrap>
            {session.title}
          </Typography>
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            {finished
              ? t('training_field_summary')
              : t('training_field_position', { count: index + 1, total: rows.length })}
          </Typography>
        </Box>
        {session.status !== 'approved' && (
          <Label color={STATUS_COLOR[session.status]}>{t(`training_week_status_${session.status}`)}</Label>
        )}
        {iconButton(
          field.sound ? 'training_field_mute' : 'training_field_unmute',
          field.sound ? 'solar:volume-loud-bold' : 'solar:volume-cross-bold',
          field.toggleSound
        )}
      </Stack>

      {away && (
        <Button
          variant="contained"
          color={away.phase.kind === 'rest' ? 'warning' : 'primary'}
          onClick={() => field.goTo(runningIndex)}
          sx={{ borderRadius: 0, flexShrink: 0 }}
        >
          {`${nameOf(away, runningIndex)} · ${clockText(away.phase.left)}`}
        </Button>
      )}

      <Box key={index} sx={{ p: 2, flexGrow: 1, overflowY: 'auto' }}>
        {finished ? (
          <Stack spacing={2} sx={{ mx: 'auto', maxWidth: 560 }}>
            <Typography variant="h4">{t('training_field_finished')}</Typography>
            {rows.map((item, position) => (
              <Card key={item.exercise.id || position}>
                <CardActionArea onClick={() => field.goTo(position)} sx={{ p: 2 }}>
                  <Stack direction="row" alignItems="center" spacing={2}>
                    <Typography variant="subtitle1" sx={{ flexGrow: 1 }}>
                      {nameOf(item, position)}
                    </Typography>
                    <Typography variant="body2" sx={{ color: 'text.secondary', whiteSpace: 'nowrap' }}>
                      {item.seconds >= 1
                        ? clockText(item.seconds - item.timer.skipped)
                        : t('training_field_no_clock')}
                    </Typography>
                  </Stack>
                </CardActionArea>
              </Card>
            ))}
            {session.result && (
              <Label color={OUTCOME_COLOR[session.result.outcome]} sx={{ alignSelf: 'flex-start' }}>
                {t(`training_result_${session.result.outcome}`)}
              </Label>
            )}
            {canRecord && (
              <Button
                size="large"
                variant={session.result ? 'soft' : 'contained'}
                startIcon={<Iconify icon="solar:clipboard-check-bold" />}
                onClick={() => setRecording(true)}
                sx={{ height: 56 }}
              >
                {t(session.result ? 'training_result_edit' : 'training_result_record')}
              </Button>
            )}
          </Stack>
        ) : (
          <Box
            sx={{
              gap: 3,
              mx: 'auto',
              display: 'grid',
              maxWidth: 1280,
              gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: 'minmax(0, 3fr) minmax(0, 2fr)' },
            }}
          >
            <Typography variant="h4" sx={{ gridColumn: '1 / -1' }}>
              {nameOf(row, index)}
            </Typography>
            {row.exercise.diagram && <FieldDrawing diagram={row.exercise.diagram} maxHeight="max(200px, 100vh - 430px)" />}
            <Typography sx={{ fontSize: 19, lineHeight: 1.5, whiteSpace: 'pre-line', overflowWrap: 'anywhere' }}>
              {row.exercise.instructions || t('training_field_no_instructions')}
            </Typography>
          </Box>
        )}
      </Box>

      <Box
        sx={{
          px: 2,
          pt: 1.5,
          flexShrink: 0,
          borderTop: 1,
          borderColor: 'divider',
          pb: 'calc(12px + env(safe-area-inset-bottom))',
        }}
      >
        <Stack spacing={1} sx={{ mx: 'auto', maxWidth: 720 }}>
          {!finished && (
            <FieldTimer
              key={index}
              row={row}
              onStart={() => field.start(index)}
              onPause={field.pause}
              onSkip={() => field.skip(index)}
              onRestart={() => field.restart(index)}
              onPlan={(plan) => field.setPlan(index, plan)}
            />
          )}
          <Stack direction="row" spacing={1.5}>
            <Button
              fullWidth
              size="large"
              variant="soft"
              color="inherit"
              disabled={index === 0}
              startIcon={<Iconify icon="eva:arrow-ios-back-fill" />}
              onClick={() => field.goTo(index - 1)}
              sx={{ height: 52 }}
            >
              {t('training_field_previous')}
            </Button>
            {index < rows.length - 1 && (
              <Button
                fullWidth
                size="large"
                variant="soft"
                color="inherit"
                endIcon={<Iconify icon="eva:arrow-ios-forward-fill" />}
                onClick={() => field.goTo(index + 1)}
                sx={{ height: 52 }}
              >
                {t('training_field_next')}
              </Button>
            )}
            {index === rows.length - 1 && (
              <Button fullWidth size="large" variant="soft" color="primary" onClick={handleFinish} sx={{ height: 52 }}>
                {t('training_field_finish')}
              </Button>
            )}
            {finished && (
              <Button fullWidth size="large" variant="soft" color="inherit" onClick={handleClose} sx={{ height: 52 }}>
                {t('training_field_exit')}
              </Button>
            )}
          </Stack>
        </Stack>
      </Box>

      {recording && (
        <SessionResultDialog
          session={session}
          simple={simple}
          workspaceId={workspaceId}
          timedMinutes={field.minutes}
          onClose={() => setRecording(false)}
        />
      )}
    </Dialog>
  );
}
