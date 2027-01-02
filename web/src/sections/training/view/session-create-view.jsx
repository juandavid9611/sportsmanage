import { useTranslation } from 'react-i18next';

import { useSearchParams } from 'src/routes/hooks';

import { DashboardContent } from 'src/layouts/dashboard';

import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useTrail, sessionTrail } from '../use-trail';
import { SessionNewEditForm } from '../session-new-edit-form';

// ----------------------------------------------------------------------

export function SessionCreateView() {
  const { t } = useTranslation();
  const params = useSearchParams();
  const week = params.get('week');
  const date = params.get('date');
  const trail = useTrail(
    sessionTrail(week && date ? { microcycleId: week, date } : null, true, t)
  );

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={t('label_new_session')}
        links={trail.links(t('label_new_session'))}
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      <SessionNewEditForm />
    </DashboardContent>
  );
}
