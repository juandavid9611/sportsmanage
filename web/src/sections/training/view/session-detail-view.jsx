import { useState, useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { useParams, useNavigate } from 'react-router-dom';

import Card from '@mui/material/Card';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';

import { paths } from 'src/routes/paths';

import { fDate } from 'src/utils/format-time';
import { localDay } from 'src/utils/training-week';
import { isTrainingStaff, getSessionAccess, isTrainingReviewer } from 'src/utils/training-session-access';

import { useGetUsers } from 'src/actions/user';
import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';
import {
  sendTrainingSession,
  deleteTrainingSession,
  reviewTrainingSession,
  useGetTrainingSession,
  useGetTrainingSettings,
} from 'src/actions/training-sessions';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useAuthContext } from 'src/auth/hooks';

import { ExerciseCard } from '../exercise-card';
import { useTrainingPdf } from '../pdf/use-training-pdf';
import { useSimpleStage } from '../load/use-simple-stage';
import { useTrail, weekHref, sessionTrail } from '../use-trail';
import { SessionResultCard } from '../load/session-result-card';
import { SessionReassignDialog } from '../session-reassign-dialog';

// ----------------------------------------------------------------------

const STATUS_COLOR = {
  draft: 'default',
  sent: 'warning',
  approved: 'success',
  rejected: 'error',
};

export function SessionDetailView() {
  const { t } = useTranslation();
  const { id } = useParams();
  const navigate = useNavigate();
  const { user } = useAuthContext();
  const { selectedWorkspace, workspaceRole } = useWorkspace();

  const { session, sessionLoading, sessionError, sessionNotFound } = useGetTrainingSession(
    selectedWorkspace,
    id
  );
  const { users } = useGetUsers(selectedWorkspace);
  const authorName = users.find((item) => item.id === session?.createdBy)?.name;

  const [deleteDialog, setDeleteDialog] = useState(false);
  const [rejectDialog, setRejectDialog] = useState(false);
  const [rejectComment, setRejectComment] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const [reassignDialog, setReassignDialog] = useState(false);
  const { exporting, exportSession, printer } = useTrainingPdf();

  const isCoach = isTrainingStaff(workspaceRole);
  const trail = useTrail(sessionTrail(session, isCoach, t));
  const go = (href) =>
    navigate(href, {
      state: trail.to(href, { name: session.title, href: paths.dashboard.trainingSessions.details(session.id) }),
    });
  const simple = useSimpleStage(isCoach ? selectedWorkspace?.id : null, session?.createdBy, session?.date);
  const { settings, settingsLoading } = useGetTrainingSettings(
    selectedWorkspace,
    isTrainingReviewer(workspaceRole)
  );

  const handleDelete = useCallback(async () => {
    setSubmitting(true);
    try {
      await deleteTrainingSession(id, selectedWorkspace?.id);
      toast.success(t('delete_success'));
      navigate(paths.dashboard.trainingSessions.list);
    } catch (error) {
      console.error(error);
      toast.error(error.message || t('label_session_action_error'));
    } finally {
      setSubmitting(false);
      setDeleteDialog(false);
    }
  }, [id, selectedWorkspace?.id, navigate, t]);

  const handleSend = useCallback(async () => {
    setSubmitting(true);
    try {
      await sendTrainingSession(id, selectedWorkspace?.id);
      toast.success(t('label_session_sent'));
    } catch (error) {
      console.error(error);
      toast.error(error.message || t('label_session_action_error'));
    } finally {
      setSubmitting(false);
    }
  }, [id, selectedWorkspace?.id, t]);

  const handleApprove = useCallback(async () => {
    setSubmitting(true);
    try {
      await reviewTrainingSession(
        id,
        { approved: true },
        selectedWorkspace?.id
      );
      toast.success(t('label_session_approved'));
    } catch (error) {
      console.error(error);
      toast.error(error.message || t('label_session_action_error'));
    } finally {
      setSubmitting(false);
    }
  }, [id, selectedWorkspace?.id, t]);

  const handleReject = useCallback(async () => {
    setSubmitting(true);
    try {
      await reviewTrainingSession(
        id,
        { approved: false, comment: rejectComment },
        selectedWorkspace?.id
      );
      toast.success(t('label_session_rejected'));
    } catch (error) {
      console.error(error);
      toast.error(error.message || t('label_session_action_error'));
    } finally {
      setSubmitting(false);
      setRejectDialog(false);
      setRejectComment('');
    }
  }, [id, rejectComment, selectedWorkspace?.id, t]);

  if (sessionLoading) return <LoadingScreen />;

  if (sessionError && !sessionNotFound) {
    return (
      <DashboardContent>
        <Typography variant="h6">{t('label_session_load_error')}</Typography>
      </DashboardContent>
    );
  }

  if (sessionNotFound) {
    return (
      <DashboardContent>
        <Typography variant="h6">{t('label_session_not_found')}</Typography>
      </DashboardContent>
    );
  }

  // Players can only open sessions once approved — drafts, pending reviews,
  // and rejections stay internal even if someone guesses/shares the URL.
  if (!isCoach && session.status !== 'approved') {
    return (
      <DashboardContent>
        <Typography variant="h6">{t('label_no_sessions')}</Typography>
      </DashboardContent>
    );
  }

  const { canEdit, canSend, canReview, canReassign, canRecord, selfReviewBlocked } = getSessionAccess(session, {
    role: workspaceRole,
    userId: user?.id,
    selfReviewEnabled: settings.selfReviewEnabled,
  });

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={session.title}
        links={trail.links(session.title)}
        action={
          <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap' }}>
            <LoadingButton
              variant="soft"
              color="inherit"
              loading={exporting}
              startIcon={<Iconify icon="mdi:file-pdf-box" />}
              onClick={() => exportSession(session, authorName)}
            >
              {t('label_export_pdf')}
            </LoadingButton>
            {canReassign && (
              <Button
                variant="soft"
                color="inherit"
                startIcon={<Iconify icon="solar:user-id-bold" />}
                onClick={() => setReassignDialog(true)}
              >
                {t('training_reassign')}
              </Button>
            )}
            {isCoach && session.exercises?.length > 0 && (
              <Button
                variant="soft"
                color="primary"
                startIcon={<Iconify icon="solar:stopwatch-bold" />}
                onClick={() => go(paths.dashboard.trainingSessions.field(session.id))}
              >
                {t('training_field')}
              </Button>
            )}
            {canEdit && (
              <Button
                variant="outlined"
                startIcon={<Iconify icon="solar:pen-bold" />}
                onClick={() => go(paths.dashboard.trainingSessions.edit(session.id))}
              >
                {t('edit')}
              </Button>
            )}
            {canEdit && (
              <Button
                variant="outlined"
                color="error"
                startIcon={<Iconify icon="solar:trash-bin-trash-bold" />}
                onClick={() => setDeleteDialog(true)}
              >
                {t('delete')}
              </Button>
            )}
            {canSend && (
              <LoadingButton
                variant="contained"
                loading={submitting}
                startIcon={<Iconify icon="iconamoon:send-fill" />}
                onClick={handleSend}
              >
                {t('label_send_to_admin')}
              </LoadingButton>
            )}
            {canReview && (
              <>
                <LoadingButton
                  variant="outlined"
                  color="error"
                  loading={submitting}
                  startIcon={<Iconify icon="solar:close-circle-bold" />}
                  onClick={() => setRejectDialog(true)}
                >
                  {t('label_reject_session')}
                </LoadingButton>
                <LoadingButton
                  variant="contained"
                  color="success"
                  loading={submitting}
                  startIcon={<Iconify icon="solar:check-circle-bold" />}
                  onClick={handleApprove}
                >
                  {t('label_approve_session')}
                </LoadingButton>
              </>
            )}
          </Stack>
        }
        slotProps={{ action: { flexShrink: 1 } }}
        sx={{
          mb: { xs: 3, md: 5 },
          // On a phone the buttons go under the title, which needs the whole width.
          '& > .MuiStack-root': {
            gap: 2,
            flexDirection: { xs: 'column', md: 'row' },
            alignItems: { xs: 'flex-start', md: 'center' },
          },
        }}
      />

      {printer}
      <Stack spacing={3}>
        {isCoach && session.microcycleId && (
          <Alert
            severity="info"
            action={
              <Button
                size="small"
                color="inherit"
                onClick={() => go(weekHref(localDay(session.date), session.microcycleId))}
              >
                {t('training_week_open')}
              </Button>
            }
          >
            {t('training_week_session_hint')}
          </Alert>
        )}
        {selfReviewBlocked && !settingsLoading && (
          <Alert severity="info">{t('training_self_review_blocked')}</Alert>
        )}

        <Card sx={{ p: 3 }}>
          <Stack direction="row" alignItems="center" spacing={2} sx={{ mb: 2 }}>
            <Label variant="soft" color={STATUS_COLOR[session.status]}>
              {t(`status_${session.status}`)}
            </Label>
            {authorName && (
              <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                {`${t('label_created_by')}: ${authorName}`}
              </Typography>
            )}
            {session.selfReviewed && (
              <Label variant="soft" color="info">
                {t('training_self_reviewed')}
              </Label>
            )}
          </Stack>

          <Stack spacing={1} sx={{ typography: 'body2' }}>
            <Stack direction="row" spacing={1} alignItems="center">
              <Iconify icon="solar:calendar-bold" width={18} />
              <span>{session.date ? fDate(session.date) : '-'}</span>
            </Stack>
            {session.location && (
              <Stack direction="row" spacing={1} alignItems="center">
                <Iconify icon="mdi:map-marker-outline" width={18} />
                <span>{session.location}</span>
              </Stack>
            )}
            {session.teamGroup && (
              <Stack direction="row" spacing={1} alignItems="center">
                <Iconify icon="mdi:account-group" width={18} />
                <span>{session.teamGroup}</span>
              </Stack>
            )}
            {session.objective && (
              <Typography variant="body2" sx={{ pt: 1 }}>
                {session.objective}
              </Typography>
            )}
          </Stack>

          {session.status === 'rejected' && session.reviewComment && (
            <Stack
              spacing={0.5}
              sx={{ mt: 2, p: 2, borderRadius: 1, bgcolor: (theme) => theme.palette.background.neutral }}
            >
              <Typography variant="subtitle2" color="error.main">
                {t('label_review_comment')}
              </Typography>
              <Typography variant="body2">{session.reviewComment}</Typography>
            </Stack>
          )}
        </Card>

        {isCoach && (
          <SessionResultCard
            session={session}
            canRecord={canRecord}
            simple={simple}
            workspaceId={selectedWorkspace?.id}
          />
        )}

        {session.exercises?.map((exercise, index) => (
          <ExerciseCard
            key={exercise.id}
            exercise={exercise}
            index={index}
            readOnly
            defaultExpanded={isCoach}
            onChange={() => {}}
          />
        ))}
      </Stack>

      {canReassign && (
        <SessionReassignDialog
          open={reassignDialog}
          onClose={() => setReassignDialog(false)}
          session={session}
          users={users}
          workspaceId={selectedWorkspace?.id}
        />
      )}

      <ConfirmDialog
        open={deleteDialog}
        onClose={() => setDeleteDialog(false)}
        title={t('delete')}
        content={t('label_confirm_delete_session')}
        action={
          <LoadingButton variant="contained" color="error" loading={submitting} onClick={handleDelete}>
            {t('delete')}
          </LoadingButton>
        }
      />

      <ConfirmDialog
        open={rejectDialog}
        onClose={() => setRejectDialog(false)}
        title={t('label_reject_session')}
        content={
          <TextField
            fullWidth
            multiline
            rows={3}
            autoFocus
            label={t('label_review_comment')}
            value={rejectComment}
            onChange={(evt) => setRejectComment(evt.target.value)}
            sx={{ mt: 1 }}
          />
        }
        action={
          <LoadingButton variant="contained" color="error" loading={submitting} onClick={handleReject}>
            {t('label_reject_session')}
          </LoadingButton>
        }
      />
    </DashboardContent>
  );
}
