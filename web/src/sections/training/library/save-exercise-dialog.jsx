import { useTranslation } from 'react-i18next';
import { useForm, FormProvider } from 'react-hook-form';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogContentText from '@mui/material/DialogContentText';

import { createTask } from 'src/actions/training-tasks';

import { toast } from 'src/components/snackbar';

import { exerciseToTask } from './library';
import { TaskChoices } from './task-choices';

// ----------------------------------------------------------------------

function SaveExercise({ exercise, workspaceId, onClose }) {
  const { t } = useTranslation();
  const methods = useForm({ defaultValues: { moment: exercise.moment || '', kind: '', physical: '', ageGroups: [] } });
  const {
    handleSubmit,
    formState: { isSubmitting },
  } = methods;
  const name = exercise.name.trim();

  const handleSave = handleSubmit(async ({ ageGroups, moment, kind, physical }) => {
    const labels = { ageGroups, moment: moment || null, kind: kind || null, physical: physical || null };
    try {
      await createTask({ ...exerciseToTask(exercise), ...labels }, workspaceId);
      toast.success(t('task_saved_from_exercise', { name }));
      onClose();
    } catch (error) {
      console.error(error);
      toast.error(error.message || t('label_session_action_error'));
    }
  });

  // No <form>: this opens over the one of the session, and submitting would reach it too.
  return (
    <FormProvider {...methods}>
      <DialogTitle>{t('task_save_exercise')}</DialogTitle>
      <DialogContent>
        <Stack spacing={3}>
          <DialogContentText>{t('task_save_exercise_hint', { name })}</DialogContentText>
          <TaskChoices />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button type="button" variant="soft" color="inherit" onClick={onClose}>
          {t('cancel')}
        </Button>
        <LoadingButton type="button" variant="contained" loading={isSubmitting} onClick={() => handleSave()}>
          {t('task_save')}
        </LoadingButton>
      </DialogActions>
    </FormProvider>
  );
}

// `exercise`: the one to save, or null when closed.
export function SaveExerciseDialog({ exercise, workspaceId, onClose }) {
  return (
    <Dialog fullWidth maxWidth="sm" open={!!exercise} onClose={onClose}>
      {exercise && <SaveExercise exercise={exercise} workspaceId={workspaceId} onClose={onClose} />}
    </Dialog>
  );
}
