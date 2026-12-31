import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, useSearchParams } from 'react-router-dom';

import Tab from '@mui/material/Tab';
import Tabs from '@mui/material/Tabs';
import Stack from '@mui/material/Stack';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';

import { paths } from 'src/routes/paths';

import { seasonAt } from 'src/utils/training-season';
import { fDateRangeShortLabel } from 'src/utils/format-time';
import { isTrainingStaff } from 'src/utils/training-session-access';
import { isDay, addDays, mondayOf, localDay } from 'src/utils/training-week';

import { useGetUsers } from 'src/actions/user';
import { useGetWeeks } from 'src/actions/microcycles';
import { useGetSeasons } from 'src/actions/season-plans';
import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';

import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useAuthContext } from 'src/auth/hooks';

import { WeekBoard } from '../week/week-board';
import { PlanningTabs } from '../planning-tabs';
import { WeekNavigator } from '../week/week-navigator';
import { SeasonContext } from '../season/season-context';
import { WeekCreateDialog } from '../week/week-create-dialog';

// ----------------------------------------------------------------------

export function WeekView() {
  const { t } = useTranslation();
  const { user } = useAuthContext();
  const { selectedWorkspace, workspaceRole } = useWorkspace();
  const workspaceId = selectedWorkspace?.id;
  const isStaff = isTrainingStaff(workspaceRole);

  // The visible week lives in the URL, so "back" and reloading keep it.
  const [params, setParams] = useSearchParams();
  const requested = params.get('date');
  const monday = mondayOf(isDay(requested) ? requested : localDay(Date.now()));
  const sunday = addDays(monday, 6);

  const { weeks, weeksLoading, weeksError } = useGetWeeks(isStaff ? workspaceId : null, monday, sunday);
  const { users } = useGetUsers(selectedWorkspace);
  const { seasons } = useGetSeasons(isStaff ? workspaceId : null);
  const [creating, setCreating] = useState(false);

  if (!selectedWorkspace || !workspaceRole) return <LoadingScreen />;
  if (!isStaff) return <Navigate to={paths.dashboard.trainingSessions.list} replace />;

  const mine = weeks.filter((item) => item.createdBy === user?.id);
  const current = weeks.find((item) => item.id === params.get('id')) || mine[0] || weeks[0];
  const authorName = (id) => users.find((item) => item.id === id)?.name || t('training_week_unknown_author');

  // The season of whoever planned the week (or is about to). It can start or end in the middle of the week.
  const coachId = current?.createdBy || user?.id;
  const season = seasonAt(seasons, coachId, monday) || seasonAt(seasons, coachId, sunday);

  const createButton = (
    <Button
      variant="contained"
      startIcon={<Iconify icon="mingcute:add-line" />}
      onClick={() => setCreating(true)}
    >
      {t('training_week_plan')}
    </Button>
  );

  return (
    <DashboardContent maxWidth="xl">
      <CustomBreadcrumbs
        heading={t('training_week_title')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('label_training_sessions'), href: paths.dashboard.trainingSessions.list },
          { name: t('training_week_title') },
        ]}
        action={!weeksLoading && !weeksError && !!weeks.length && !mine.length && createButton}
        sx={{ mb: 3 }}
      />

      <PlanningTabs value="week" role={workspaceRole} />

      <WeekNavigator monday={monday} onChange={(date) => setParams(date ? { date } : {})} />

      {weeks.length > 1 && (
        <Tabs
          value={current.id}
          onChange={(_, id) => setParams({ date: monday, id })}
          variant="scrollable"
          sx={{ mb: 3 }}
        >
          {weeks.map((item) => (
            <Tab
              key={item.id}
              value={item.id}
              label={`${authorName(item.createdBy)} · ${fDateRangeShortLabel(`${item.startDate}T12:00:00`, `${item.endDate}T12:00:00`, true)}`}
            />
          ))}
        </Tabs>
      )}

      {season && !weeksLoading && <SeasonContext plan={season} monday={monday} sx={{ mb: 3 }} />}

      {weeksLoading && <LoadingScreen />}
      {weeksError && <Alert severity="error">{t('training_week_load_error')}</Alert>}

      {!weeksLoading && !weeksError && !current && (
        <EmptyContent
          filled
          title={t('training_week_empty')}
          description={t('training_week_empty_hint')}
          action={<Stack sx={{ mt: 3 }}>{createButton}</Stack>}
          sx={{ py: 10 }}
        />
      )}

      {current && (
        <WeekBoard
          key={current.id}
          weekId={current.id}
          workspaceId={workspaceId}
          role={workspaceRole}
          userId={user?.id}
          authorName={authorName(current.createdBy)}
          simple={season?.stage === 'initiation'}
        />
      )}

      {creating && (
        <WeekCreateDialog
          onClose={() => setCreating(false)}
          onCreated={(week) => setParams({ date: mondayOf(week.startDate), id: week.id })}
          workspaceId={workspaceId}
          userId={user?.id}
          startDate={monday}
          season={seasonAt(seasons, user?.id, monday) || seasonAt(seasons, user?.id, sunday)}
        />
      )}
    </DashboardContent>
  );
}
