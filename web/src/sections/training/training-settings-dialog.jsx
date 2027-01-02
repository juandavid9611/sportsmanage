import dayjs from 'dayjs';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Switch from '@mui/material/Switch';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import DialogTitle from '@mui/material/DialogTitle';
import ListItemText from '@mui/material/ListItemText';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import { MobileTimePicker } from '@mui/x-date-pickers/MobileTimePicker';

import { fDate } from 'src/utils/format-time';
import { addDays } from 'src/utils/training-week';

import { updateTrainingSettings } from 'src/actions/training-sessions';

import { toast } from 'src/components/snackbar';

// ----------------------------------------------------------------------

const OPTIONS = [
  { name: 'visibleToPlayers', label: 'training_setting_visible', hint: 'training_setting_visible_hint' },
  { name: 'selfReviewEnabled', label: 'training_setting_self_review', hint: 'training_setting_self_review_hint' },
];

const A_MONDAY = '2027-01-04';
const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6];

// Each field saves on its own: these are independent club-wide decisions.
export function TrainingSettingsDialog({ open, onClose, settings, workspaceId }) {
  const { t } = useTranslation();
  const [saving, setSaving] = useState(false);

  const handleChange = async (name, value) => {
    setSaving(true);
    try {
      await updateTrainingSettings({ [name]: value }, workspaceId);
      toast.success(t('update_success'));
    } catch (error) {
      console.error(error);
      toast.error(error.message || t('label_session_action_error'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog fullWidth maxWidth="xs" open={open} onClose={onClose}>
      <DialogTitle>{t('training_settings')}</DialogTitle>

      <DialogContent>
        <Stack spacing={3}>
          {OPTIONS.map(({ name, label, hint }) => (
            <Stack key={name} direction="row" spacing={2} alignItems="flex-start">
              <ListItemText
                primary={t(label)}
                secondary={t(hint)}
                primaryTypographyProps={{ typography: 'subtitle2', mb: 0.5 }}
              />
              <Switch
                checked={settings[name]}
                disabled={saving}
                onChange={(event) => handleChange(name, event.target.checked)}
                inputProps={{ 'aria-label': t(label) }}
              />
            </Stack>
          ))}

          <Stack spacing={1.5}>
            <ListItemText
              primary={t('training_setting_deadline')}
              secondary={t('training_setting_deadline_hint')}
              primaryTypographyProps={{ typography: 'subtitle2', mb: 0.5 }}
            />
            <TextField
              select
              size="small"
              disabled={saving}
              label={t('training_setting_deadline_day')}
              value={settings.deadlineWeekday}
              onChange={(event) => handleChange('deadlineWeekday', Number(event.target.value))}
            >
              {WEEKDAYS.map((weekday) => (
                <MenuItem key={weekday} value={weekday} sx={{ textTransform: 'capitalize' }}>
                  {fDate(`${addDays(A_MONDAY, weekday)}T12:00:00`, 'dddd')}
                </MenuItem>
              ))}
            </TextField>
            <MobileTimePicker
              disabled={saving}
              label={t('training_setting_deadline_time')}
              value={dayjs(`2027-01-04T${settings.deadlineTime}`)}
              onAccept={(value) => value?.isValid() && handleChange('deadlineTime', value.format('HH:mm'))}
              slotProps={{ textField: { size: 'small' } }}
            />
          </Stack>
        </Stack>
      </DialogContent>

      <DialogActions>
        <Button variant="soft" color="inherit" onClick={onClose}>
          {t('label_close')}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
