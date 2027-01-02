import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Checkbox from '@mui/material/Checkbox';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import FormControlLabel from '@mui/material/FormControlLabel';

// ----------------------------------------------------------------------

// Two uses with the same list of sessions:
// - 'review': the admin marks which sessions go back, each with its comment.
// - 'version': the coach marks which approved sessions to open again.
export function WeekChangesDialog({ mode, week, onClose, onConfirm }) {
  const { t } = useTranslation();
  const isReview = mode === 'review';
  const [comment, setComment] = useState('');
  const [marked, setMarked] = useState({}); // { [sessionId]: comment }
  const [sending, setSending] = useState(false);

  const sessions = isReview ? week.sessions.filter((session) => session.status === 'sent') : week.sessions;
  const ids = Object.keys(marked);
  const incomplete = isReview && (ids.some((id) => !marked[id].trim()) || (!ids.length && !comment.trim()));

  const toggle = (id) =>
    setMarked((current) => {
      const { [id]: previous, ...rest } = current;
      return previous === undefined ? { ...current, [id]: '' } : rest;
    });

  const handleConfirm = async () => {
    setSending(true);
    await onConfirm(
      isReview ? { approved: false, comment, sessions: ids.map((id) => ({ id, comment: marked[id] })) } : ids
    );
    setSending(false);
  };

  return (
    <Dialog open fullWidth maxWidth="sm" onClose={sending ? undefined : onClose}>
      <DialogTitle>{t(isReview ? 'training_week_request_changes' : 'training_week_new_version')}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            {t(isReview ? 'training_week_request_changes_hint' : 'training_week_new_version_hint')}
          </Typography>

          {sessions.map((session) => (
            <Stack key={session.id} spacing={1}>
              <FormControlLabel
                control={<Checkbox checked={session.id in marked} onChange={() => toggle(session.id)} />}
                label={session.title}
              />
              {isReview && session.id in marked && (
                <TextField
                  size="small"
                  multiline
                  label={t('training_week_what_to_change')}
                  value={marked[session.id]}
                  onChange={(event) => setMarked({ ...marked, [session.id]: event.target.value })}
                  inputProps={{ maxLength: 2000 }}
                />
              )}
            </Stack>
          ))}

          {isReview && (
            <TextField
              size="small"
              multiline
              minRows={2}
              label={t('training_week_general_comment')}
              value={comment}
              onChange={(event) => setComment(event.target.value)}
              inputProps={{ maxLength: 2000 }}
            />
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button variant="soft" color="inherit" disabled={sending} onClick={onClose}>
          {t('cancel')}
        </Button>
        <LoadingButton variant="contained" loading={sending} disabled={incomplete} onClick={handleConfirm}>
          {t(isReview ? 'training_week_request_changes' : 'training_week_new_version')}
        </LoadingButton>
      </DialogActions>
    </Dialog>
  );
}
