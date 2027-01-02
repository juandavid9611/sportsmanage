import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import MenuItem from '@mui/material/MenuItem';

import { Field } from 'src/components/hook-form';

import { KINDS, MOMENTS, PHYSICAL, AGE_GROUPS } from './library';

// ----------------------------------------------------------------------

// The labels of a task, the same ones the library filters by. Inside a react-hook-form context.
export function TaskChoices() {
  const { t } = useTranslation();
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
  return (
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
  );
}
