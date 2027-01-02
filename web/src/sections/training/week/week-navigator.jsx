import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Tooltip from '@mui/material/Tooltip';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';

import { addDays } from 'src/utils/training-week';
import { fDateRangeShortLabel } from 'src/utils/format-time';

import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

// `onChange(monday)`, or `onChange(null)` to go back to the current week.
export function WeekNavigator({ monday, onChange }) {
  const { t } = useTranslation();

  const arrow = (label, icon, amount) => (
    <Tooltip title={t(label)}>
      <IconButton aria-label={t(label)} onClick={() => onChange(addDays(monday, amount))}>
        <Iconify icon={icon} />
      </IconButton>
    </Tooltip>
  );

  return (
    <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: 3 }}>
      {arrow('training_week_previous', 'eva:arrow-ios-back-fill', -7)}
      <Typography variant="h6">
        {fDateRangeShortLabel(`${monday}T12:00:00`, `${addDays(monday, 6)}T12:00:00`, true)}
      </Typography>
      {arrow('training_week_next', 'eva:arrow-ios-forward-fill', 7)}
      <Button size="small" variant="soft" onClick={() => onChange(null)}>
        {t('training_week_today')}
      </Button>
    </Stack>
  );
}
