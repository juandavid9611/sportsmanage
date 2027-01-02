import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import LoadingButton from '@mui/lab/LoadingButton';

import { getWeekAccess } from 'src/utils/training-session-access';

import { submitWeek, reviewWeek, revalidateWeeks, createWeekVersion } from 'src/actions/microcycles';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';

import { WeekSubmitDialog } from './week-submit-dialog';
import { WeekChangesDialog } from './week-changes-dialog';

// ----------------------------------------------------------------------

// What each person can do with the week now, and the notices about its review.
// `beforeSubmit` saves what is still being typed and answers false if it could not.
export function WeekActions({ week, workspaceId, role, userId, settings, beforeSubmit }) {
  const { t } = useTranslation();
  const [dialog, setDialog] = useState(null); // 'submit' | 'review' | 'version'
  const [busy, setBusy] = useState(false);
  const access = getWeekAccess(week, { role, userId, selfReviewEnabled: settings.selfReviewEnabled });

  const run = async (action, message) => {
    setBusy(true);
    try {
      await action();
      toast.success(t(message));
      setDialog(null);
    } catch (error) {
      console.error(error);
      if (error?.status === 409) revalidateWeeks();
      toast.error(t(error?.status === 409 ? 'training_week_changed_meanwhile' : 'training_week_action_error'));
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = async () => {
    const saved = await beforeSubmit();
    if (!saved) {
      setDialog(null);
      return;
    }
    await run(() => submitWeek({ ...week, updatedAt: saved }, workspaceId), 'training_week_submitted');
  };

  const buttons = (
    <Stack direction="row" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
      {access.canEdit && (
        <LoadingButton
          variant="contained"
          startIcon={<Iconify icon="iconamoon:send-fill" />}
          onClick={() => setDialog('submit')}
        >
          {t('training_week_submit')}
        </LoadingButton>
      )}
      {access.canReview && (
        <>
          <LoadingButton
            variant="contained"
            color="success"
            loading={busy && !dialog}
            startIcon={<Iconify icon="solar:check-circle-bold" />}
            onClick={() => run(() => reviewWeek(week, { approved: true }, workspaceId), 'training_week_approved')}
          >
            {t('training_week_approve')}
          </LoadingButton>
          <LoadingButton variant="soft" color="error" disabled={busy} onClick={() => setDialog('review')}>
            {t('training_week_request_changes')}
          </LoadingButton>
        </>
      )}
      {access.canReopen && (
        <LoadingButton variant="soft" onClick={() => setDialog('version')}>
          {t('training_week_new_version')}
        </LoadingButton>
      )}
    </Stack>
  );

  return (
    <Stack spacing={2}>
      {week.matchesChanged && <Alert severity="warning">{t('training_week_matches_changed')}</Alert>}
      {week.status === 'rejected' && (
        <Alert severity="warning">
          {week.reviewComment || t('training_week_has_changes')}
          {week.sessions
            .filter((session) => session.status === 'rejected')
            .map((session) => (
              <div key={session.id}>{`${session.title}: ${session.reviewComment || ''}`}</div>
            ))}
        </Alert>
      )}
      {week.status === 'approved' && week.reviewComment && <Alert severity="success">{week.reviewComment}</Alert>}
      {access.selfReviewBlocked && <Alert severity="info">{t('training_week_self_review_blocked')}</Alert>}
      {access.canReview && <Alert severity="info">{t('training_week_review_hint')}</Alert>}
      {buttons}

      {dialog === 'submit' && (
        <WeekSubmitDialog week={week} onClose={() => setDialog(null)} onSubmit={handleSubmit} />
      )}
      {dialog === 'review' && (
        <WeekChangesDialog
          mode="review"
          week={week}
          onClose={() => setDialog(null)}
          onConfirm={(review) => run(() => reviewWeek(week, review, workspaceId), 'training_week_changes_sent')}
        />
      )}
      {dialog === 'version' && (
        <WeekChangesDialog
          mode="version"
          week={week}
          onClose={() => setDialog(null)}
          onConfirm={(ids) => run(() => createWeekVersion(week, ids, workspaceId), 'training_week_version_created')}
        />
      )}
    </Stack>
  );
}
