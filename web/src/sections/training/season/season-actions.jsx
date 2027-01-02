import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';

import { getWeekAccess } from 'src/utils/training-session-access';

import {
  submitSeason,
  reviewSeason,
  revalidateSeasons,
  createSeasonVersion,
} from 'src/actions/season-plans';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';

import { SeasonChecks } from './season-checks';

// ----------------------------------------------------------------------

// Submit, review and new version, of the season or of one `mesocycle`.
// `beforeSubmit` saves what is still being typed and answers the saved `updatedAt`, or false if it could not.
export function SeasonActions({
  plan,
  mesocycle,
  checks,
  workspaceId,
  role,
  userId,
  settings,
  beforeSubmit,
}) {
  const { t } = useTranslation();
  const [dialog, setDialog] = useState(null); // 'submit' | 'changes' | 'version'
  const [comment, setComment] = useState('');
  const [busy, setBusy] = useState(false);

  const part = mesocycle || plan;
  const what = mesocycle ? 'mesocycle' : 'season';
  const access = getWeekAccess(
    { status: part.status, createdBy: plan.createdBy },
    { role, userId, selfReviewEnabled: settings.selfReviewEnabled }
  );

  const run = async (action, message) => {
    setBusy(true);
    try {
      await action();
      toast.success(t(message));
      setDialog(null);
      setComment('');
    } catch (error) {
      console.error(error);
      if (error?.status === 409) revalidateSeasons();
      toast.error(
        t(error?.status === 409 ? 'season_changed_meanwhile' : 'training_week_action_error')
      );
    } finally {
      setBusy(false);
    }
  };

  const submit = () =>
    run(async () => {
      const updatedAt = beforeSubmit ? await beforeSubmit() : plan.updatedAt;
      if (!updatedAt) throw new Error('The plan could not be saved');
      await submitSeason({ ...plan, updatedAt }, mesocycle?.id, workspaceId);
    }, 'season_submitted');

  const review = (approved) =>
    run(
      () => reviewSeason(plan, mesocycle?.id, { approved, comment }, workspaceId),
      approved ? 'season_approved' : 'season_changes_sent'
    );

  return (
    <Stack spacing={2}>
      {part.status === 'rejected' && <Alert severity="warning">{part.reviewComment}</Alert>}
      {part.status === 'approved' && part.reviewComment && (
        <Alert severity="success">{part.reviewComment}</Alert>
      )}
      {access.selfReviewBlocked && (
        <Alert severity="info">{t('training_week_self_review_blocked')}</Alert>
      )}

      <Stack direction="row" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
        {access.canEdit && (
          <Button
            variant="contained"
            startIcon={<Iconify icon="iconamoon:send-fill" />}
            onClick={() => setDialog('submit')}
          >
            {t(`season_submit_${what}`)}
          </Button>
        )}
        {access.canReview && (
          <>
            <LoadingButton
              variant="contained"
              color="success"
              loading={busy && !dialog}
              startIcon={<Iconify icon="solar:check-circle-bold" />}
              onClick={() => review(true)}
            >
              {t(`season_approve_${what}`)}
            </LoadingButton>
            <Button
              variant="soft"
              color="error"
              disabled={busy}
              onClick={() => setDialog('changes')}
            >
              {t('training_week_request_changes')}
            </Button>
          </>
        )}
        {access.canReopen && (
          <Button variant="soft" onClick={() => setDialog('version')}>
            {t('training_week_new_version')}
          </Button>
        )}
      </Stack>

      <Dialog
        open={!!dialog}
        fullWidth
        maxWidth="sm"
        onClose={busy ? undefined : () => setDialog(null)}
      >
        <DialogTitle>
          {dialog === 'submit' && t(`season_submit_${what}`)}
          {dialog === 'changes' && t('training_week_request_changes')}
          {dialog === 'version' && t('training_week_new_version')}
        </DialogTitle>
        <DialogContent>
          {dialog === 'submit' && (
            <Stack spacing={2}>
              <SeasonChecks checks={checks} />
              <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                {t(`season_submit_${what}_hint`)}
              </Typography>
            </Stack>
          )}
          {dialog === 'changes' && (
            <TextField
              autoFocus
              fullWidth
              multiline
              minRows={3}
              label={t('season_changes_label')}
              value={comment}
              onChange={(event) => setComment(event.target.value)}
              inputProps={{ maxLength: 2000 }}
              sx={{ mt: 1 }}
            />
          )}
          {dialog === 'version' && (
            <Typography variant="body2">{t(`season_version_${what}_hint`)}</Typography>
          )}
        </DialogContent>
        <DialogActions>
          <Button variant="soft" color="inherit" disabled={busy} onClick={() => setDialog(null)}>
            {t('cancel')}
          </Button>
          {dialog === 'submit' && (
            <LoadingButton
              variant="contained"
              loading={busy}
              disabled={checks.errors.length > 0}
              onClick={submit}
            >
              {t(`season_submit_${what}`)}
            </LoadingButton>
          )}
          {dialog === 'changes' && (
            <LoadingButton
              variant="contained"
              loading={busy}
              disabled={!comment.trim()}
              onClick={() => review(false)}
            >
              {t('training_week_request_changes')}
            </LoadingButton>
          )}
          {dialog === 'version' && (
            <LoadingButton
              variant="contained"
              loading={busy}
              onClick={() =>
                run(
                  () => createSeasonVersion(plan, mesocycle?.id, workspaceId),
                  'season_version_created'
                )
              }
            >
              {t('training_week_new_version')}
            </LoadingButton>
          )}
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
