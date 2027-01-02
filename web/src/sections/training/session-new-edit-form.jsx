import { z as zod } from 'zod';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { zodResolver } from '@hookform/resolvers/zod';
import { useMemo, useState, useCallback } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import InputAdornment from '@mui/material/InputAdornment';

import { paths } from 'src/routes/paths';
import { useSearchParams } from 'src/routes/hooks';

import { uuidv4 } from 'src/utils/uuidv4';
import { fTimestamp } from 'src/utils/format-time';
import { plannedLoad } from 'src/utils/training-load';
import { localDay, sessionMinutes } from 'src/utils/training-week';

import { useWorkspace } from 'src/workspace/workspace-provider';
import {
  sendTrainingSession,
  createTrainingSession,
  updateTrainingSession,
} from 'src/actions/training-sessions';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { Form, Field } from 'src/components/hook-form';

import { useAuthContext } from 'src/auth/hooks';

import { ExerciseCard } from './exercise-card';
import { useTrail, weekHref } from './use-trail';
import { useAuthorName } from './use-author-name';
import { EffortField } from './load/effort-field';
import { useTrainingPdf } from './pdf/use-training-pdf';
import { useSimpleStage } from './load/use-simple-stage';
import { TaskPickerDialog } from './library/task-picker-dialog';
import { showFormErrors, useUnsavedWarning } from './unsaved-work';
import { SaveExerciseDialog } from './library/save-exercise-dialog';

// ----------------------------------------------------------------------

export function getSessionSchema(t) {
  return zod.object({
    title: zod.string().min(1, { message: t('title_required') }),
    date: zod.union([zod.string(), zod.number()]),
    location: zod.string().optional(),
    teamGroup: zod.string().optional(),
    objective: zod.string().optional(),
    expectedRpe: zod.number().nullable(),
  });
}

const ADD_BUTTON = {
  py: 1.75,
  borderRadius: 2.5,
  borderStyle: 'dashed',
  borderWidth: 2,
  borderColor: 'divider',
  color: 'text.secondary',
  '&:hover': { borderColor: 'primary.main', bgcolor: 'primary.lighter' },
};

function emptyExercise() {
  return {
    id: uuidv4(),
    name: '',
    durationMinutes: '',
    instructions: '',
    diagram: null,
  };
}

// ----------------------------------------------------------------------

export function SessionNewEditForm({ currentSession }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { state } = useLocation();
  const { back } = useTrail();
  const { selectedWorkspace } = useWorkspace();

  // Opened from the board of a week: ?week=&date=&event=&location=
  const searchParams = useSearchParams();
  const weekId = currentSession ? currentSession.microcycleId : searchParams.get('week');
  const initialDate = currentSession?.date || searchParams.get('date');

  const [exercises, setExercises] = useState(currentSession?.exercises?.length ? currentSession.exercises : [emptyExercise()]);
  const [loadedExercises] = useState(exercises);

  const [picking, setPicking] = useState(false);
  const [savingExercise, setSavingExercise] = useState(null);

  const SessionSchema = useMemo(() => getSessionSchema(t), [t]);

  const methods = useForm({
    mode: 'all',
    resolver: zodResolver(SessionSchema),
    defaultValues: {
      title: currentSession?.title || '',
      date: fTimestamp(initialDate) || Date.now(),
      location: currentSession?.location || (!currentSession && searchParams.get('location')) || '',
      teamGroup: currentSession?.teamGroup || '',
      objective: currentSession?.objective || '',
      expectedRpe: currentSession?.expectedRpe ?? null,
    },
  });

  const {
    watch,
    setValue,
    handleSubmit,
    formState: { isDirty, isSubmitting },
  } = methods;

  const { dialog: unsavedDialog, leave } = useUnsavedWarning(isDirty || exercises !== loadedExercises);

  const { exporting, exportSession, printer } = useTrainingPdf();
  const authorName = useAuthorName(currentSession?.createdBy);

  const { user } = useAuthContext();
  const simple = useSimpleStage(selectedWorkspace?.id, currentSession?.createdBy || user?.id, initialDate);
  const expectedRpe = watch('expectedRpe');
  const load = plannedLoad({ exercises, expectedRpe });

  const handleAddExercise = useCallback(() => {
    setExercises((prev) => [...prev, emptyExercise()]);
  }, []);

  // From the library: it takes the place of the empty exercise a new session starts with.
  const handlePickTask = useCallback((exercise) => {
    setExercises((prev) => [...prev.filter((item) => item.name || item.instructions || item.diagram), exercise]);
  }, []);

  const handleChangeExercise = useCallback((updated) => {
    setExercises((prev) => prev.map((exercise) => (exercise.id === updated.id ? updated : exercise)));
  }, []);

  const handleRemoveExercise = useCallback((id) => {
    setExercises((prev) => prev.filter((exercise) => exercise.id !== id));
  }, []);

  const handleDuplicateExercise = useCallback((id) => {
    setExercises((prev) => {
      const index = prev.findIndex((exercise) => exercise.id === id);
      if (index === -1) return prev;
      const clone = { ...prev[index], id: uuidv4() };
      return [...prev.slice(0, index + 1), clone, ...prev.slice(index + 1)];
    });
  }, []);

  const handleExportPdf = () =>
    exportSession({ ...methods.getValues(), exercises, status: currentSession?.status || 'draft' }, authorName);

  const persist = useCallback(
    async (data, status) => {
      if (status === 'sent' && !exercises.some((exercise) => exercise.name?.trim())) {
        toast.error(t('label_session_needs_exercise'));
        return;
      }

      const payload = {
        title: data.title,
        date: new Date(fTimestamp(data.date)).toISOString(),
        location: data.location || '',
        teamGroup: data.teamGroup || '',
        objective: data.objective || '',
        expectedRpe: data.expectedRpe,
        exercises: exercises.map((exercise) => ({
          ...exercise,
          durationMinutes: Number(exercise.durationMinutes) || 0,
        })),
        ...(!currentSession && weekId && { microcycleId: weekId, eventId: searchParams.get('event') }),
      };

      // Just under the API's limit for all the diagrams of a session (3.5 MB): only a very freehand-heavy
      // session gets here. Say so instead of letting the save fail with a generic error after the fact.
      const MAX_PAYLOAD_BYTES = 3400 * 1000;
      const payloadBytes = new Blob([JSON.stringify(payload)]).size;
      if (payloadBytes > MAX_PAYLOAD_BYTES) {
        toast.error(t('label_session_too_large', { size: Math.round(payloadBytes / 1024) }));
        return;
      }

      try {
        const saved = currentSession?.id
          ? await updateTrainingSession({ ...payload, id: currentSession.id }, selectedWorkspace?.id)
          : await createTrainingSession(payload, selectedWorkspace?.id);

        if (status === 'sent') {
          try {
            await sendTrainingSession(saved.id, selectedWorkspace?.id);
          } catch (sendError) {
            // The draft is saved; only the submission failed. Stay on the form.
            console.error(sendError);
            toast.error(sendError.message || t('label_session_action_error'));
            // avoid a second "create" on retry: continue on the saved draft
            if (!currentSession?.id) {
              leave(() => navigate(paths.dashboard.trainingSessions.edit(saved.id), { replace: true, state }));
            }
            return;
          }
        }

        toast.success(currentSession?.id ? t('update_success') : t('create_success'));
        if (weekId) {
          const href = weekHref(localDay(saved.date), weekId);
          leave(() => navigate(href, { state: back(href) }));
          return;
        }
        // Saving never changes status (a rejected session stays rejected until
        // it is sent again), so land on the tab where the session really is.
        const landingStatus = status === 'sent' ? 'sent' : saved.status;
        leave(() => navigate(`${paths.dashboard.trainingSessions.list}?status=${landingStatus}`));
      } catch (error) {
        console.error(error);
        toast.error(error.message || t('label_session_action_error'));
      }
    },
    [back, currentSession, exercises, leave, navigate, searchParams, state, selectedWorkspace?.id, t, weekId]
  );

  const onSaveDraft = handleSubmit((data) => persist(data, 'draft'), showFormErrors);
  const onSendToAdmin = handleSubmit((data) => persist(data, 'sent'), showFormErrors);

  return (
    <Form methods={methods} onSubmit={onSaveDraft}>
      {printer}
      {unsavedDialog}
      <Stack spacing={3}>
        <Card sx={{ p: 3, borderRadius: 2.5 }}>
          <Stack spacing={3}>
            <Stack direction="row" alignItems="center" spacing={1.5}>
              <Box
                sx={{
                  width: 40,
                  height: 40,
                  borderRadius: 1.5,
                  flexShrink: 0,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  bgcolor: 'primary.lighter',
                }}
              >
                <Iconify icon="solar:clipboard-text-bold" width={20} sx={{ color: 'primary.dark' }} />
              </Box>
              <Typography variant="subtitle1">{t('label_session_general_info')}</Typography>
            </Stack>

            <Field.Text
              name="title"
              label={t('label_session_title')}
              variant="standard"
              sx={{ '& .MuiInputBase-input': { fontSize: 22, fontWeight: 800 } }}
            />

            <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)' }, gap: 3 }}>
              <Field.MobileDateTimePicker name="date" label={t('start_date')} />

              <Field.Text
                name="location"
                label={t('label_location')}
                InputProps={{
                  startAdornment: (
                    <InputAdornment position="start">
                      <Iconify icon="solar:map-point-bold" sx={{ color: 'text.disabled' }} />
                    </InputAdornment>
                  ),
                }}
              />

              <Box sx={{ gridColumn: '1 / -1' }}>
                <Field.Text
                  name="teamGroup"
                  label={t('label_team_group')}
                  InputProps={{
                    startAdornment: (
                      <InputAdornment position="start">
                        <Iconify icon="solar:users-group-rounded-bold" sx={{ color: 'text.disabled' }} />
                      </InputAdornment>
                    ),
                  }}
                />
              </Box>

              <Box sx={{ gridColumn: '1 / -1' }}>
                <Field.Text
                  name="objective"
                  label={t('label_objective')}
                  multiline
                  rows={2}
                  InputProps={{
                    startAdornment: (
                      <InputAdornment position="start" sx={{ alignSelf: 'flex-start', mt: 1.75 }}>
                        <Iconify icon="solar:target-bold" sx={{ color: 'text.disabled' }} />
                      </InputAdornment>
                    ),
                  }}
                />
              </Box>
            </Box>

            {!simple && (
              <EffortField
                label={t('training_effort_planned')}
                hint={
                  load === null
                    ? t('training_effort_planned_hint')
                    : t('training_load_planned_sum', { minutes: sessionMinutes({ exercises }), effort: expectedRpe, load })
                }
                value={expectedRpe}
                onChange={(value) => setValue('expectedRpe', value, { shouldDirty: true })}
              />
            )}
          </Stack>
        </Card>

        {exercises.map((exercise, index) => (
          <ExerciseCard
            authorId={currentSession?.createdBy}
            key={exercise.id}
            exercise={exercise}
            index={index}
            onChange={handleChangeExercise}
            onRemove={() => handleRemoveExercise(exercise.id)}
            onDuplicate={() => handleDuplicateExercise(exercise.id)}
            onSaveToLibrary={() => setSavingExercise(exercise)}
          />
        ))}

        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
          <Button
            type="button"
            fullWidth
            size="large"
            color="inherit"
            variant="outlined"
            startIcon={<Iconify icon="mingcute:add-line" />}
            onClick={handleAddExercise}
            sx={ADD_BUTTON}
          >
            {t('label_add_exercise')}
          </Button>
          <Button
            type="button"
            fullWidth
            size="large"
            color="inherit"
            variant="outlined"
            startIcon={<Iconify icon="solar:notes-bold" />}
            onClick={() => setPicking(true)}
            sx={ADD_BUTTON}
          >
            {t('task_add_from_library')}
          </Button>
        </Stack>
        <TaskPickerDialog open={picking} onClose={() => setPicking(false)} onPick={handlePickTask} />
        <SaveExerciseDialog
          exercise={savingExercise}
          workspaceId={selectedWorkspace?.id}
          onClose={() => setSavingExercise(null)}
        />

        <Stack direction="row" spacing={2} useFlexGap justifyContent="flex-end" sx={{ flexWrap: 'wrap' }}>
          <LoadingButton
            type="button"
            variant="outlined"
            color="inherit"
            loading={exporting}
            startIcon={<Iconify icon="mdi:file-pdf-box" />}
            onClick={handleExportPdf}
          >
            {t('label_export_pdf')}
          </LoadingButton>

          <Button
            type="button"
            variant="outlined"
            color="inherit"
            onClick={() => {
              const href = weekId
                ? weekHref(localDay(initialDate || Date.now()), weekId)
                : paths.dashboard.trainingSessions.list;
              navigate(href, { state: back(href) });
            }}
          >
            {t('label_close')}
          </Button>

          <LoadingButton
            type="button"
            variant={weekId ? 'contained' : 'soft'}
            loading={isSubmitting}
            onClick={onSaveDraft}
          >
            {t(weekId ? 'training_week_save_session' : 'label_save_draft')}
          </LoadingButton>

          {!weekId && (
            <LoadingButton type="button" variant="contained" loading={isSubmitting} onClick={onSendToAdmin}>
              {t('label_send_to_admin')}
            </LoadingButton>
          )}
        </Stack>
      </Stack>
    </Form>
  );
}
