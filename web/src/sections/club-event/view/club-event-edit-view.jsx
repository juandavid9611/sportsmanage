import { useTranslation } from 'react-i18next';

import { paths } from 'src/routes/paths';

import { useWorkspaceChangeRedirect } from 'src/hooks/use-workspace-change-redirect';

import { DashboardContent } from 'src/layouts/dashboard';

import { SplashScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { ClubEventNewEditForm } from '../club-event-new-edit-form';

// ----------------------------------------------------------------------

export function ClubEventEditView({ clubEvent }) {
  const { t } = useTranslation();
  // Redirect to the event list when the workspace changes
  const { isRedirecting } = useWorkspaceChangeRedirect(paths.dashboard.events.root);

  if (isRedirecting) {
    return <SplashScreen />;
  }

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={t('edit')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('nav_matches'), href: paths.dashboard.events.root },
          { name: clubEvent?.name },
        ]}
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      <ClubEventNewEditForm currentClubEvent={clubEvent} />
    </DashboardContent>
  );
}
