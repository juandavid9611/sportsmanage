import { useTranslation } from 'react-i18next';

import Button from '@mui/material/Button';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';
import { RouterLink } from 'src/routes/components';

import { isTrainingStaff } from 'src/utils/training-session-access';

import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';

import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { PlanningTabs } from '../planning-tabs';
import { useLibrary } from '../library/use-library';
import { TaskBrowser } from '../library/task-browser';

// ----------------------------------------------------------------------

function Library() {
  const { t } = useTranslation();
  const router = useRouter();
  const library = useLibrary();

  return (
    <>
      <CustomBreadcrumbs
        heading={t('task_library')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('label_training_sessions'), href: paths.dashboard.trainingSessions.list },
          { name: t('task_library') },
        ]}
        action={
          <Button
            variant="contained"
            startIcon={<Iconify icon="mingcute:add-line" />}
            component={RouterLink}
            href={paths.dashboard.trainingSessions.newTask}
          >
            {t('task_new')}
          </Button>
        }
        sx={{ mb: { xs: 3, md: 5 } }}
      />
      <PlanningTabs value="library" role={library.role} />
      <TaskBrowser
        library={library}
        onOpen={(task) => router.push(paths.dashboard.trainingSessions.task(task.id))}
      />
    </>
  );
}

// The library is for the staff: a player who opens the link sees that, without asking the API.
export function StaffOnly({ children }) {
  const { t } = useTranslation();
  const { workspaceRole } = useWorkspace();
  if (!workspaceRole) return <LoadingScreen />;
  return (
    <DashboardContent>
      {isTrainingStaff(workspaceRole) ? children : <EmptyContent filled title={t('task_staff_only')} sx={{ py: 10 }} />}
    </DashboardContent>
  );
}

export function LibraryView() {
  return (
    <StaffOnly>
      <Library />
    </StaffOnly>
  );
}
