import { useTranslation } from 'react-i18next';

import { paths } from 'src/routes/paths';

import { useAccountType } from 'src/hooks/use-account-type';

import { DashboardContent } from 'src/layouts/dashboard';

import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { CareerSummaryCard } from 'src/sections/career/career-summary-card';

import { UserNewEditForm } from '../user-new-edit-form';

// ----------------------------------------------------------------------

export function UserEditView({ user: currentUser }) {
  const { t } = useTranslation();
  const isClub = useAccountType() === 'club';
  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={t('edit')}
        links={[
          {
            name: t('app'),
            href: paths.dashboard.root,
          },
          {
            name: t('user'),
            href: paths.dashboard.admin.user.list,
          },
          { name: currentUser?.name },
        ]}
        sx={{
          mb: { xs: 3, md: 5 },
        }}
      />
      <UserNewEditForm
        currentUser={currentUser}
        isAdmin
        sidebar={
          isClub && currentUser?.id ? (
            <CareerSummaryCard
              userId={currentUser?.id}
              href={paths.dashboard.career.user(currentUser?.id)}
              sx={{ mt: 3 }}
            />
          ) : null
        }
      />
    </DashboardContent>
  );
}
