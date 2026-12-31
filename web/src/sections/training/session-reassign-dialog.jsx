import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';

import { isTrainingStaff } from 'src/utils/training-session-access';

import { reassignTrainingSession } from 'src/actions/training-sessions';

import { toast } from 'src/components/snackbar';

// ----------------------------------------------------------------------

export function SessionReassignDialog({ open, onClose, session, users, workspaceId }) {
  const { t } = useTranslation();
  const [userId, setUserId] = useState('');
  const [saving, setSaving] = useState(false);

  // `role` of a user listed by category is the role in that category.
  const candidates = users.filter((user) => isTrainingStaff(user.role) && user.id !== session.createdBy);

  const handleClose = () => {
    setUserId('');
    onClose();
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      await reassignTrainingSession(session.id, userId, workspaceId);
      toast.success(t('training_reassign_success'));
      handleClose();
    } catch (error) {
      console.error(error);
      toast.error(error.message || t('label_session_action_error'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog fullWidth maxWidth="xs" open={open} onClose={handleClose}>
      <DialogTitle>{t('training_reassign')}</DialogTitle>

      <DialogContent>
        <TextField
          select
          fullWidth
          size="small"
          sx={{ mt: 1 }}
          label={t('training_new_author')}
          value={userId}
          onChange={(event) => setUserId(event.target.value)}
          disabled={!candidates.length}
          helperText={t(candidates.length ? 'training_reassign_hint' : 'training_reassign_empty')}
        >
          {candidates.map((user) => (
            <MenuItem key={user.id} value={user.id}>
              {user.name}
            </MenuItem>
          ))}
        </TextField>
      </DialogContent>

      <DialogActions>
        <Button variant="soft" color="inherit" onClick={handleClose}>
          {t('cancel')}
        </Button>
        <LoadingButton variant="contained" loading={saving} disabled={!userId} onClick={handleSave}>
          {t('training_reassign')}
        </LoadingButton>
      </DialogActions>
    </Dialog>
  );
}
