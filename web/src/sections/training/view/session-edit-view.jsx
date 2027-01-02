import { useTranslation } from 'react-i18next';
import { Navigate, useParams } from 'react-router-dom';

import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';

import { getSessionAccess } from 'src/utils/training-session-access';

import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetTrainingSession } from 'src/actions/training-sessions';

import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useAuthContext } from 'src/auth/hooks';

import { useTrail, sessionTrail } from '../use-trail';
import { SessionNewEditForm } from '../session-new-edit-form';

// ----------------------------------------------------------------------

export function SessionEditView() {
  const { t } = useTranslation();
  const { id } = useParams();
  const { user } = useAuthContext();
  const { selectedWorkspace, realWorkspaceRole } = useWorkspace();

  const { session, sessionLoading, sessionError, sessionNotFound } = useGetTrainingSession(
    selectedWorkspace,
    id
  );

  const trail = useTrail(sessionTrail(session, true, t));
  const details = paths.dashboard.trainingSessions.details(id);

  if (sessionLoading) return <LoadingScreen />;

  if (sessionNotFound || sessionError || !session) {
    return (
      <DashboardContent>
        <Typography variant="h6">
          {sessionError && !sessionNotFound
            ? t('label_session_load_error')
            : t('label_session_not_found')}
        </Typography>
      </DashboardContent>
    );
  }

  // Only the author edits, and only drafts and rejected sessions (the API enforces it too).
  if (!getSessionAccess(session, { role: realWorkspaceRole, userId: user?.id }).canEdit) {
    return <Navigate to={paths.dashboard.trainingSessions.details(session.id)} replace />;
  }

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={t('label_edit_session')}
        links={trail.links(
          t('edit'),
          // The week opens this form at once: the session is still the step before.
          trail.trail.some((crumb) => crumb.href === details)
            ? []
            : [{ name: session.title, href: details, state: { trail: trail.trail } }]
        )}
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      <SessionNewEditForm currentSession={session} />
    </DashboardContent>
  );
}
