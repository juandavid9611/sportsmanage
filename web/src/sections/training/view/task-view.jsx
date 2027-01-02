import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';
import { RouterLink } from 'src/routes/components';

import { shareTask, createTask, deleteTask } from 'src/actions/training-tasks';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { StaffOnly } from './library-view';
import { TaskForm } from '../library/task-form';
import { SequenceBoard } from '../sequence-board';
import { getTaskAccess } from '../library/library';
import { useTask, useLibrary } from '../library/use-library';
import { TaskFacts, TaskLabels, FavoriteButton } from '../library/task-browser';

// ----------------------------------------------------------------------

function Text({ title, children }) {
  if (!children) return null;
  return (
    <Box>
      <Typography variant="subtitle2" sx={{ mb: 0.5 }}>
        {title}
      </Typography>
      <Typography variant="body2" sx={{ whiteSpace: 'pre-line', color: 'text.secondary' }}>
        {children}
      </Typography>
    </Box>
  );
}

function Task({ id, edit }) {
  const { t } = useTranslation();
  const router = useRouter();
  const { tasks, who, workspaceId } = useLibrary();
  const { task, taskLoading, taskError } = useTask(id);
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const { library, task: taskPath } = paths.dashboard.trainingSessions;

  if (taskLoading) return <LoadingScreen />;
  const access = getTaskAccess(task, who);
  if (!task || taskError || (edit && !access.canEdit)) {
    return (
      <EmptyContent
        filled
        title={t('task_not_found')}
        action={
          <Button variant="soft" component={RouterLink} href={library} sx={{ mt: 2 }}>
            {t('task_library')}
          </Button>
        }
        sx={{ py: 10 }}
      />
    );
  }

  const run = async (action, message, next) => {
    setBusy(true);
    try {
      const result = await action();
      toast.success(t(message));
      if (next) router.push(next(result));
    } catch (error) {
      console.error(error);
      toast.error(error.message || t('label_session_action_error'));
    } finally {
      setBusy(false);
    }
  };

  const share = (to, message, next) => run(() => shareTask(task.id, to, workspaceId), message, next);
  const copy = () => {
    const { id: _, share: __, validated, favorite, hasDiagram, createdBy, createdAt, updatedAt, ...body } = task;
    return run(() => createTask(body, workspaceId), 'task_copied', (saved) => taskPath(saved.id));
  };

  const action = (label, icon, onClick, props) => (
    <Button
      key={label}
      variant="soft"
      color="inherit"
      disabled={busy}
      startIcon={<Iconify icon={icon} />}
      onClick={onClick}
      {...props}
    >
      {t(label)}
    </Button>
  );

  return (
    <>
      <CustomBreadcrumbs
        heading={task.name}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('task_library'), href: library },
          ...(edit ? [{ name: task.name, href: taskPath(task.id) }, { name: t('edit') }] : [{ name: task.name }]),
        ]}
        sx={{ mb: 3 }}
      />
      {edit ? (
        <TaskForm key={task.id} task={task} workspaceId={workspaceId} />
      ) : (
        <Stack spacing={3}>
          <Stack direction="row" useFlexGap spacing={1} alignItems="center" sx={{ flexWrap: 'wrap' }}>
            <FavoriteButton
              task={{ ...task, favorite: tasks.some((item) => item.id === task.id && item.favorite) }}
              workspaceId={workspaceId}
            />
            {access.canEdit &&
              action('task_edit', 'solar:pen-bold', () => router.push(paths.dashboard.trainingSessions.editTask(task.id)))}
            {action('task_copy', 'mdi:content-duplicate', copy)}
            {access.canPropose &&
              action('task_propose', 'mdi:send', () => share('proposed', 'task_propose_done'))}
            {access.canWithdraw &&
              action('task_withdraw', 'mdi:undo', () => share('private', 'task_withdraw_done'))}
            {access.canPublish &&
              action('task_publish', 'mdi:account-group', () => share('club', 'task_publish_done'), {
                variant: 'contained',
                color: 'primary',
              })}
            {access.canReturn &&
              action('task_return', 'mdi:undo', () => share('private', 'task_return_done', () => library))}
            {access.canUnpublish &&
              action('task_unpublish', 'mdi:eye-off-outline', () =>
                share('private', 'task_unpublish_done', access.mine ? undefined : () => library)
              )}
            {access.canEdit &&
              action('task_delete', 'solar:trash-bin-trash-bold', () => setDeleting(true), { color: 'error' })}
          </Stack>

          <Box sx={{ gap: 3, display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'minmax(0, 7fr) minmax(0, 5fr)' } }}>
            <Card
              sx={{
                p: 2,
                alignSelf: 'start',
                '&:has([data-board-expanded])': { zIndex: 'auto', overflow: 'visible' },
              }}
            >
              {task.diagram ? (
                <SequenceBoard value={task.diagram} readOnly fileName={task.name} authorId={task.createdBy ?? null} />
              ) : (
                <EmptyContent title={t('task_no_drawing')} sx={{ py: 6 }} />
              )}
            </Card>
            <Card sx={{ p: 3, alignSelf: 'start' }}>
              <Stack spacing={2.5}>
                <Stack direction="row" useFlexGap spacing={0.75} sx={{ flexWrap: 'wrap' }}>
                  <TaskLabels task={task} />
                  {task.ageGroups?.map((group) => (
                    <Label key={group} variant="outlined">
                      {t(`task_age_${group}`)}
                    </Label>
                  ))}
                </Stack>
                <TaskFacts task={task} />
                <Text title={t('task_principle')}>{task.principle}</Text>
                <Text title={t('label_instructions')}>{task.instructions}</Text>
                <Text title={t('task_variants')}>{task.variants}</Text>
              </Stack>
            </Card>
          </Box>
        </Stack>
      )}

      <ConfirmDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        title={t('task_delete')}
        content={t('task_delete_confirm')}
        action={
          <Button
            variant="contained"
            color="error"
            disabled={busy}
            onClick={() => run(() => deleteTask(task.id, workspaceId), 'delete_success', () => library)}
          >
            {t('task_delete')}
          </Button>
        }
      />
    </>
  );
}

export function TaskView({ id, edit = false }) {
  return (
    <StaffOnly>
      <Task id={id} edit={edit} />
    </StaffOnly>
  );
}

function NewTask() {
  const { t } = useTranslation();
  const { workspaceId } = useLibrary();
  return (
    <>
      <CustomBreadcrumbs
        heading={t('task_new')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('task_library'), href: paths.dashboard.trainingSessions.library },
          { name: t('task_new') },
        ]}
        sx={{ mb: 3 }}
      />
      <TaskForm workspaceId={workspaceId} />
    </>
  );
}

export function TaskCreateView() {
  return (
    <StaffOnly>
      <NewTask />
    </StaffOnly>
  );
}
