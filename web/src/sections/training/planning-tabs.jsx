import { useTranslation } from 'react-i18next';

import Tab from '@mui/material/Tab';
import Tabs from '@mui/material/Tabs';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { isTrainingReviewer } from 'src/utils/training-session-access';

import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

const TABS = [
  { value: 'season', label: 'season_title', icon: 'solar:flag-bold', href: paths.dashboard.trainingSessions.season },
  { value: 'week', label: 'training_tab_week', icon: 'solar:calendar-bold', href: paths.dashboard.trainingSessions.week },
  { value: 'sessions', label: 'label_training_sessions', icon: 'mdi:notebook-outline', href: paths.dashboard.trainingSessions.list },
  { value: 'library', label: 'task_library', icon: 'solar:notes-bold', href: paths.dashboard.trainingSessions.library },
  { value: 'inbox', label: 'training_inbox_title', icon: 'solar:inbox-in-bold', href: paths.dashboard.trainingSessions.inbox, reviewer: true },
];

// Staff only: players just have their approved sessions.
export function PlanningTabs({ value, role }) {
  const { t } = useTranslation();
  return (
    <Tabs value={value} variant="scrollable" sx={{ mb: 3 }}>
      {TABS.filter((tab) => !tab.reviewer || isTrainingReviewer(role)).map((tab) => (
        <Tab
          key={tab.value}
          value={tab.value}
          label={t(tab.label)}
          icon={<Iconify icon={tab.icon} />}
          iconPosition="start"
          component={RouterLink}
          href={tab.href}
        />
      ))}
    </Tabs>
  );
}
