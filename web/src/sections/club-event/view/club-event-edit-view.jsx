import { useTranslation } from 'react-i18next';

import { paths } from 'src/routes/paths';

import { useWorkspaceChangeRedirect } from 'src/hooks/use-workspace-change-redirect';

import { eventListPath, eventListLabelKey } from 'src/utils/club-event-view';

import { DashboardContent } from 'src/layouts/dashboard';

import { SplashScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { EVENT_LIST_ROUTES } from '../event-list-routes';
import { ClubEventNewEditForm } from '../club-event-new-edit-form';

// ----------------------------------------------------------------------

export function ClubEventEditView({ clubEvent }) {
  const { t } = useTranslation();
  // Redirect to the event list when the workspace changes
  const listPath = eventListPath(clubEvent, EVENT_LIST_ROUTES);
  const { isRedirecting } = useWorkspaceChangeRedirect(listPath);

  if (isRedirecting) {
    return <SplashScreen />;
  }

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={t('edit')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t(eventListLabelKey(clubEvent)), href: listPath },
          { name: clubEvent?.name },
        ]}
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      <ClubEventNewEditForm currentClubEvent={clubEvent} />
    </DashboardContent>
  );
}
