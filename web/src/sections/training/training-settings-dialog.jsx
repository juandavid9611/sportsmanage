import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Switch from '@mui/material/Switch';
import DialogTitle from '@mui/material/DialogTitle';
import ListItemText from '@mui/material/ListItemText';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';

import { updateTrainingSettings } from 'src/actions/training-sessions';

import { toast } from 'src/components/snackbar';

// ----------------------------------------------------------------------

const OPTIONS = [
  { name: 'visibleToPlayers', label: 'training_setting_visible', hint: 'training_setting_visible_hint' },
  { name: 'selfReviewEnabled', label: 'training_setting_self_review', hint: 'training_setting_self_review_hint' },
];

// Each switch saves on its own: these are two independent club-wide decisions.
export function TrainingSettingsDialog({ open, onClose, settings, workspaceId }) {
  const { t } = useTranslation();
  const [saving, setSaving] = useState(false);

  const handleChange = async (name, checked) => {
    setSaving(true);
    try {
      await updateTrainingSettings({ [name]: checked }, workspaceId);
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
