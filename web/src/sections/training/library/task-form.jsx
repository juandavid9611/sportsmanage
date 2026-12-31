import { z as zod } from 'zod';
import { useMemo, useState } from 'react';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { zodResolver } from '@hookform/resolvers/zod';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import MenuItem from '@mui/material/MenuItem';
import LoadingButton from '@mui/lab/LoadingButton';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { createTask, updateTask } from 'src/actions/training-tasks';

import { toast } from 'src/components/snackbar';
import { Form, Field } from 'src/components/hook-form';

import { SequenceBoard } from '../sequence-board';
import { KINDS, MOMENTS, PHYSICAL, AGE_GROUPS } from './library';

// ----------------------------------------------------------------------

const NUMBERS = ['minPlayers', 'maxPlayers', 'length', 'width', 'durationMinutes'];
const CHOICES = ['moment', 'kind', 'physical'];

const getTaskSchema = (t) => {
  const number = (min, max) =>
    zod.union([
      zod.literal(''),
      zod.coerce
        .number()
        .int()
        .min(min, { message: t('task_number_range', { min, max }) })
        .max(max, { message: t('task_number_range', { min, max }) }),
    ]);
  const text = (max) => zod.string().max(max, { message: t('task_too_long', { max }) });
  return zod
    .object({
      name: text(200).trim().min(1, { message: t('title_required') }),
      principle: text(200),
      instructions: text(3000),
      variants: text(1500),
      moment: zod.string(),
      kind: zod.string(),
      physical: zod.string(),
      ageGroups: zod.array(zod.string()),
      minPlayers: number(1, 50),
      maxPlayers: number(1, 50),
      length: number(1, 130),
      width: number(1, 130),
      durationMinutes: number(0, 600),
    })
    .refine((data) => !data.minPlayers || !data.maxPlayers || data.minPlayers <= data.maxPlayers, {
      path: ['maxPlayers'],
      message: t('task_players_order'),
    });
};

// `task`: the one being edited, or nothing for a new one.
export function TaskForm({ task, workspaceId }) {
  const { t } = useTranslation();
  const router = useRouter();
  const [diagram, setDiagram] = useState(task?.diagram || null);
  const schema = useMemo(() => getTaskSchema(t), [t]);

  const methods = useForm({
    mode: 'onTouched',
    resolver: zodResolver(schema),
    defaultValues: {
      name: task?.name || '',
      principle: task?.principle || '',
      instructions: task?.instructions || '',
      variants: task?.variants || '',
      ageGroups: task?.ageGroups || [],
      ...Object.fromEntries([...CHOICES, ...NUMBERS].map((name) => [name, task?.[name] || ''])),
    },
  });
  const {
    handleSubmit,
    formState: { isSubmitting },
  } = methods;

  const back = task ? paths.dashboard.trainingSessions.task(task.id) : paths.dashboard.trainingSessions.library;

  const onSubmit = handleSubmit(async (data) => {
    const body = {
      ...data,
      ...Object.fromEntries([...CHOICES, ...NUMBERS].map((name) => [name, data[name] || null])),
      durationMinutes: data.durationMinutes || 0,
      diagram,
    };
    try {
      const saved = task ? await updateTask(task.id, body, workspaceId) : await createTask(body, workspaceId);
      toast.success(t(task ? 'update_success' : 'create_success'));
      router.push(paths.dashboard.trainingSessions.task(saved.id));
    } catch (error) {
      console.error(error);
      toast.error(error.message || t('label_session_action_error'));
    }
  });

  const choice = (name, options, prefix) => (
    <Field.Select name={name} label={t(`task_filter_${name}`)}>
      <MenuItem value="">{t('task_none')}</MenuItem>
      {options.map((option) => (
        <MenuItem key={option} value={option}>
          {t(`${prefix}_${option}`)}
        </MenuItem>
      ))}
    </Field.Select>
  );
  const number = (name) => (
    <Field.Text name={name} type="number" label={t(`task_${name}`)} InputLabelProps={{ shrink: true }} />
  );

  return (
    <Form methods={methods} onSubmit={onSubmit}>
      <Stack spacing={3}>
        <Card sx={{ p: 3 }}>
          <Stack spacing={3}>
            <Field.Text name="name" label={t('task_name')} />
            <Field.Text name="principle" label={t('task_principle')} helperText={t('task_principle_hint')} />
            <Box sx={{ gap: 3, display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)' } }}>
              {choice('moment', MOMENTS, 'task_moment')}
              {choice('kind', KINDS, 'task_kind')}
              {choice('physical', PHYSICAL, 'training_orientation')}
              <Field.MultiSelect
                chip
                checkbox
                name="ageGroups"
                label={t('task_filter_ageGroup')}
                options={AGE_GROUPS.map((value) => ({ value, label: t(`task_age_${value}`) }))}
              />
            </Box>
            <Box
              sx={{ gap: 2, display: 'grid', gridTemplateColumns: { xs: 'repeat(2, 1fr)', md: 'repeat(5, 1fr)' } }}
            >
              {NUMBERS.map((name) => (
                <Box key={name}>{number(name)}</Box>
              ))}
            </Box>
            <Field.Text name="instructions" label={t('label_instructions')} multiline minRows={5} />
            <Field.Text name="variants" label={t('task_variants')} multiline minRows={2} />
          </Stack>
        </Card>

        <Card sx={{ p: 2, '&:has([data-board-expanded])': { zIndex: 'auto', overflow: 'visible' } }}>
          <SequenceBoard value={diagram} onChange={setDiagram} fileName={task?.name || t('label_exercise')} />
        </Card>

        <Stack direction="row" spacing={2} justifyContent="flex-end">
          <Button type="button" variant="soft" color="inherit" onClick={() => router.push(back)}>
            {t('cancel')}
          </Button>
          <LoadingButton type="submit" variant="contained" loading={isSubmitting}>
            {t('task_save')}
          </LoadingButton>
        </Stack>
      </Stack>
    </Form>
  );
}
