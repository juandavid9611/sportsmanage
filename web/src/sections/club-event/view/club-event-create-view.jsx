import { useTranslation } from 'react-i18next';

import { paths } from 'src/routes/paths';

import { DashboardContent } from 'src/layouts/dashboard';

import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { ClubEventNewEditForm } from '../club-event-new-edit-form';

// ----------------------------------------------------------------------

export function ClubEventCreateView() {
  const { t } = useTranslation();
  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={t('label_create_a_new_event')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('nav_matches'), href: paths.dashboard.events.root },
          { name: t('label_new_event') },
        ]}
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      <ClubEventNewEditForm />
    </DashboardContent>
  );
}
