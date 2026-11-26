import dayjs from 'dayjs';
import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import { DatePicker } from '@mui/x-date-pickers/DatePicker';

import { FinanceCategoryFilter } from 'src/sections/finanzas/finance-category-filter';

// ----------------------------------------------------------------------
// Filter row of the area landing pages. Each filter renders only when its handler is passed:
// window (last 30 / 90 / 365 days), category ('all' = no workspace_id) and month (year/month picker,
// never a native date input). Stacked on phones, in a row from `sm`.

export const WINDOW_OPTIONS = [30, 90, 365];

export function AreaFilters({
  days,
  onDaysChange,
  category,
  categories,
  onCategoryChange,
  period,
  onPeriodChange,
}) {
  const { t } = useTranslation();

  return (
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} sx={{ mb: 3 }}>
      {onPeriodChange && (
        <DatePicker
          label={t('label_area_month')}
          views={['year', 'month']}
          openTo="month"
          value={period ? dayjs(`${period}-01`) : null}
          onChange={(value) => {
            if (value && dayjs(value).isValid()) onPeriodChange(dayjs(value).format('YYYY-MM'));
          }}
          slotProps={{ textField: { size: 'small', sx: { width: { xs: 1, sm: 200 } } } }}
        />
      )}

      {onDaysChange && (
        <TextField
          select
          size="small"
          label={t('label_area_window')}
          value={days}
          onChange={(event) => onDaysChange(Number(event.target.value))}
          sx={{ width: { xs: 1, sm: 200 } }}
        >
          {WINDOW_OPTIONS.map((option) => (
            <MenuItem key={option} value={option}>
              {t('label_last_n_days', { count: option })}
            </MenuItem>
          ))}
        </TextField>
      )}

      {onCategoryChange && (
        <FinanceCategoryFilter
          value={category}
          onChange={onCategoryChange}
          categories={categories || []}
          sx={{ width: { xs: 1, sm: 'auto' } }}
        />
      )}
    </Stack>
  );
}
