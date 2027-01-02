import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Dialog from '@mui/material/Dialog';
import IconButton from '@mui/material/IconButton';
import DialogTitle from '@mui/material/DialogTitle';
import DialogContent from '@mui/material/DialogContent';

import { uuidv4 } from 'src/utils/uuidv4';

import { fetchTask } from 'src/actions/training-tasks';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';

import { useLibrary } from './use-library';
import { taskToExercise } from './library';
import { TaskBrowser } from './task-browser';

// ----------------------------------------------------------------------

function Picker({ onPick, onClose }) {
  const { t } = useTranslation();
  const library = useLibrary();
  const [loading, setLoading] = useState(false);

  const handleOpen = async (task) => {
    if (loading) return;
    setLoading(true);
    try {
      const complete = task.hasDiagram && !task.diagram ? await fetchTask(task.id, library.workspaceId) : task;
      onPick(taskToExercise(complete, uuidv4(), { principle: t('task_principle'), variants: t('task_variants') }));
      toast.success(t('task_added', { name: task.name }));
      onClose();
    } catch (error) {
      console.error(error);
      toast.error(error.message || t('task_load_error'));
      setLoading(false);
    }
  };

  return <TaskBrowser library={library} onOpen={handleOpen} />;
}

// `onPick`: gets a new exercise, a copy of the task.
export function TaskPickerDialog({ open, onClose, onPick }) {
  const { t } = useTranslation();
  return (
    <Dialog fullWidth maxWidth="lg" open={open} onClose={onClose}>
      <DialogTitle sx={{ pr: 8 }}>
        {t('task_pick_title')}
        <IconButton aria-label={t('label_close')} onClick={onClose} sx={{ position: 'absolute', top: 16, right: 16 }}>
          <Iconify icon="mingcute:close-line" />
        </IconButton>
      </DialogTitle>
      <DialogContent sx={{ pb: 3, minHeight: '60vh' }}>
        <Picker onPick={onPick} onClose={onClose} />
      </DialogContent>
    </Dialog>
  );
}
