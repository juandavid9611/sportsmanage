import { mutate } from 'swr';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import MenuItem from '@mui/material/MenuItem';
import Collapse from '@mui/material/Collapse';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { getWeekAccess } from 'src/utils/training-session-access';
import { atHour, localDay, sessionMinutes } from 'src/utils/training-week';

import { useGetTrainingSessions, useGetTrainingSettings } from 'src/actions/training-sessions';
import { deleteWeek, useGetWeek, addSessionToWeek, removeSessionFromWeek } from 'src/actions/microcycles';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { LoadingScreen } from 'src/components/loading-screen';

import { WeekActions } from './week-actions';
import { WeekHistory } from './week-history';
import { WeekDayCard } from './week-day-card';
import { useWeekAutosave } from './use-week-autosave';
import { useTrainingPdf } from '../pdf/use-training-pdf';
import { WEEK_TYPES, STATUS_COLOR } from './week-options';

// ----------------------------------------------------------------------

export function WeekBoard({ weekId, workspaceId, role, userId, authorName }) {
  const { t } = useTranslation();
  const { week, weekLoading, weekError } = useGetWeek(workspaceId, weekId);

  if (weekLoading) return <LoadingScreen />;
  if (weekError || !week) return <Alert severity="error">{t('training_week_load_error')}</Alert>;
  return <Board week={week} workspaceId={workspaceId} role={role} userId={userId} authorName={authorName} />;
}

const SAVE_TEXT = {
  saved: 'training_week_saved',
  dirty: 'training_week_saving',
  saving: 'training_week_saving',
  error: 'training_week_save_error',
  conflict: 'training_week_conflict',
};

function Board({ week, workspaceId, role, userId, authorName }) {
  const { t } = useTranslation();
  const router = useRouter();
  const { form, state, change, changeDay, flush, reset } = useWeekAutosave(week, workspaceId);
  const { settings } = useGetTrainingSettings({ id: workspaceId }, true);
  const { sessions: allSessions } = useGetTrainingSessions({ id: workspaceId });

  const { exporting, exportWeek } = useTrainingPdf();

  const [details, setDetails] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);

  const { canEdit } = getWeekAccess(week, { role, userId });
  const plan = Object.fromEntries(form.days.map((day) => [day.date, day]));
  // Mine, in the dates of the week and in no week yet.
  const loose = canEdit
    ? allSessions.filter(
        (item) =>
          !item.microcycleId &&
          item.createdBy === userId &&
          ['draft', 'rejected'].includes(item.status) &&
          localDay(item.date) >= week.startDate &&
          localDay(item.date) <= week.endDate
      )
    : [];
  const minutes = week.sessions.reduce((total, item) => total + sessionMinutes(item), 0);

  const run = async (action, message) => {
    setBusy(true);
    try {
      await action();
      if (message) toast.success(t(message));
    } catch (error) {
      console.error(error);
      toast.error(t('training_week_action_error'));
    } finally {
      setBusy(false);
    }
  };

  const newSession = (day, training) => {
    const query = new URLSearchParams({ week: week.id, date: training && !training.allDay ? training.start : atHour(day.date) });
    if (training) {
      query.set('event', training.id);
      if (training.location) query.set('location', training.location);
    }
    router.push(`${paths.dashboard.trainingSessions.new}?${query}`);
  };

  const text = (name, label, rows = 2) => (
    <TextField
      size="small"
      multiline
      minRows={rows}
      disabled={!canEdit}
      label={t(label)}
      value={form[name] || ''}
      onChange={(event) => change({ [name]: event.target.value })}
      inputProps={{ maxLength: 2000 }}
    />
  );

  return (
    <Stack spacing={3}>
      <Card sx={{ p: { xs: 2, md: 3 } }}>
        <Stack spacing={2}>
          <Stack direction="row" alignItems="center" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
            <Label color={STATUS_COLOR[week.status]}>{t(`training_week_status_${week.status}`)}</Label>
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {authorName}
            </Typography>
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {t('training_week_summary', { count: week.sessions.length, minutes })}
            </Typography>
            {week.version > 1 && <Label variant="outlined">{t('training_week_version', { count: week.version })}</Label>}
            {week.late && <Label color="error">{t('training_week_late')}</Label>}
            <Box sx={{ flexGrow: 1 }} />
            {canEdit && (
              <Typography
                variant="caption"
                role="status"
                sx={{ color: ['error', 'conflict'].includes(state) ? 'error.main' : 'text.secondary' }}
              >
                {t(SAVE_TEXT[state])}
              </Typography>
            )}
          </Stack>

          {state === 'conflict' && (
            <Alert
              severity="warning"
              action={
                <Button size="small" color="inherit" onClick={() => mutate((key) => typeof key === 'string' && key.includes(week.id)).then((all) => reset(all.find((item) => item?.id === week.id) || week))}>
                  {t('training_week_conflict_reload')}
                </Button>
              }
            >
              {t('training_week_conflict_hint')}
            </Alert>
          )}
          {state === 'error' && (
            <Alert
              severity="error"
              action={
                <Button size="small" color="inherit" onClick={flush}>
                  {t('training_week_retry')}
                </Button>
              }
            >
              {t('training_week_save_error_hint')}
            </Alert>
          )}

          <Box sx={{ gap: 2, display: 'grid', gridTemplateColumns: { xs: '1fr', md: '3fr 1fr' } }}>
            {text('objective', 'training_week_objective', 1)}
            <TextField
              select
              size="small"
              disabled={!canEdit}
              label={t('training_week_type')}
              value={form.type || ''}
              onChange={(event) => change({ type: event.target.value || null })}
            >
              <MenuItem value="">{t('training_week_none')}</MenuItem>
              {WEEK_TYPES.map((type) => (
                <MenuItem key={type} value={type}>
                  {t(`training_week_type_${type}`)}
                </MenuItem>
              ))}
            </TextField>
          </Box>

          <Collapse in={details} unmountOnExit>
            <Box sx={{ gap: 2, pt: 1, display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'repeat(3, 1fr)' } }}>
              {text('matchPlan', 'training_week_match_plan', 3)}
              {text('principles', 'training_week_principles', 3)}
              {text('setPieces', 'training_week_set_pieces', 3)}
            </Box>
          </Collapse>

          <Stack direction="row" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
            <Button
              size="small"
              variant="soft"
              color="inherit"
              startIcon={<Iconify icon={details ? 'eva:arrow-ios-upward-fill' : 'eva:arrow-ios-downward-fill'} />}
              onClick={() => setDetails(!details)}
            >
              {t(details ? 'training_week_less' : 'training_week_more')}
            </Button>
            <LoadingButton
              size="small"
              variant="soft"
              color="inherit"
              loading={exporting}
              startIcon={<Iconify icon="mdi:file-pdf-box" />}
              onClick={() => exportWeek({ ...week, ...form, days: week.days, plan: form.days }, authorName)}
            >
              {t('label_export_pdf')}
            </LoadingButton>
            {canEdit && !week.submittedAt && (
              <Button size="small" variant="soft" color="error" onClick={() => setDeleting(true)}>
                {t('training_week_delete')}
              </Button>
            )}
          </Stack>

          <WeekActions
            week={week}
            workspaceId={workspaceId}
            role={role}
            userId={userId}
            settings={settings}
            beforeSubmit={flush}
          />
        </Stack>
      </Card>

      {loose.length > 0 && (
        <Card sx={{ p: 2 }}>
          <Typography variant="subtitle2" sx={{ mb: 1 }}>
            {t('training_week_loose')}
          </Typography>
          <Stack direction="row" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
            {loose.map((session) => (
              <Button
                key={session.id}
                size="small"
                variant="soft"
                disabled={busy}
                startIcon={<Iconify icon="mingcute:add-line" />}
                onClick={() =>
                  run(() => addSessionToWeek(week.id, session.id, workspaceId), 'training_week_session_added')
                }
              >
                {session.title}
              </Button>
            ))}
          </Stack>
        </Card>
      )}

      <Box
        sx={{
          gap: 2,
          display: 'grid',
          alignItems: 'start',
          gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', md: 'repeat(3, 1fr)', lg: 'repeat(4, 1fr)' },
        }}
      >
        {week.days.map((day) => (
          <WeekDayCard
            key={day.date}
            day={day}
            plan={plan[day.date] || {}}
            sessions={week.sessions.filter((session) => session.day === day.date)}
            canEdit={canEdit}
            busy={busy}
            onChange={(changes) => changeDay(day.date, changes)}
            onNewSession={(training) => newSession(day, training)}
            onOpen={(session) => router.push(paths.dashboard.trainingSessions[canEdit ? 'edit' : 'details'](session.id))}
            onRemove={(session) =>
              run(() => removeSessionFromWeek(week.id, session.id, workspaceId), 'training_week_session_removed')
            }
          />
        ))}
      </Box>

      <WeekHistory week={week} workspaceId={workspaceId} />

      <ConfirmDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        title={t('training_week_delete')}
        content={t('training_week_delete_confirm')}
        action={
          <LoadingButton
            variant="contained"
            color="error"
            loading={busy}
            onClick={() =>
              run(async () => {
                await deleteWeek(week.id, workspaceId);
                setDeleting(false);
              }, 'training_week_deleted')
            }
          >
            {t('delete')}
          </LoadingButton>
        }
      />
    </Stack>
  );
}
