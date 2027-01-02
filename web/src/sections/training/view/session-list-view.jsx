import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useSearchParams } from 'react-router-dom';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import CardContent from '@mui/material/CardContent';

import { paths } from 'src/routes/paths';

import { fDate } from 'src/utils/format-time';

import { useGetUsers } from 'src/actions/user';
import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetTrainingSessions } from 'src/actions/training-sessions';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useTrail } from '../use-trail';


// ----------------------------------------------------------------------

const STATUS_OPTIONS = [
  { value: '', label: 'label_all' },
  { value: 'draft', label: 'status_draft' },
  { value: 'sent', label: 'status_sent' },
  { value: 'approved', label: 'status_approved' },
  { value: 'rejected', label: 'status_rejected' },
];

// values below are i18n keys, resolved via t() at render time.
const MONTH_NAMES = [
  'month_jan_abbr',
  'month_feb_abbr',
  'month_mar_abbr',
  'month_apr_abbr',
  'month_may_abbr',
  'month_jun_abbr',
  'month_jul_abbr',
  'month_aug_abbr',
  'month_sep_abbr',
  'month_oct_abbr',
  'month_nov_abbr',
  'month_dec_abbr',
];

function monthKey(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;
}

const STATUS_COLOR = {
  draft: 'default',
  sent: 'warning',
  approved: 'success',
  rejected: 'error',
};

export function SessionListView() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { selectedWorkspace, workspaceRole } = useWorkspace();
  const isCoach = workspaceRole === 'coach' || workspaceRole === 'admin' || workspaceRole === 'team_owner';

  // Coming back from "save as draft"/"send" carries ?status= so the list lands
  // on the filter that actually has the session just saved.
  const [searchParams] = useSearchParams();
  const requestedStatus = searchParams.get('status');
  // Ignore unknown values (e.g. a hand-edited URL) so the tabs never get a
  // value that matches no tab.
  const statusFromNav = STATUS_OPTIONS.some((opt) => opt.value && opt.value === requestedStatus)
    ? requestedStatus
    : '';

  const [statusFilter, setStatusFilter] = useState(statusFromNav);

  const { to } = useTrail();
  const go = (href) => {
    const { list } = paths.dashboard.trainingSessions;
    const here = statusFilter ? `${list}?status=${statusFilter}` : list;
    navigate(href, { state: to(href, { name: t('label_training_sessions'), href: here }) });
  };

  const { sessions, countsByStatus, sessionsLoading, sessionsError } =
    useGetTrainingSessions(selectedWorkspace);
  const { users } = useGetUsers(selectedWorkspace);
  const authorNames = useMemo(
    () => Object.fromEntries(users.map((item) => [item.id, item.name])),
    [users]
  );

  // Players only ever see sessions once the admin approved them — drafts,
  // pending reviews, and rejections stay internal to coach/admin/team_owner.
  const visibleSessions = useMemo(
    () => (isCoach ? sessions : sessions.filter((session) => session.status === 'approved')),
    [sessions, isCoach]
  );

  const statusFilteredSessions = useMemo(
    () =>
      isCoach && statusFilter
        ? visibleSessions.filter((session) => session.status === statusFilter)
        : visibleSessions,
    [visibleSessions, statusFilter, isCoach]
  );

  // Derive available months from the (status-filtered) sessions, newest first.
  const months = useMemo(() => {
    const seen = new Map();
    statusFilteredSessions.forEach((session) => {
      if (!session.date) return;
      const d = new Date(session.date);
      if (Number.isNaN(d.getTime())) return;
      const key = monthKey(d);
      if (!seen.has(key)) {
        seen.set(key, { key, label: `${t(MONTH_NAMES[d.getMonth()])} ${d.getFullYear()}` });
      }
    });
    return [...seen.values()].sort((a, b) => b.key.localeCompare(a.key));
  }, [statusFilteredSessions, t]);

  const defaultMonth = useMemo(() => {
    const currentKey = monthKey(new Date());
    return months.find((m) => m.key === currentKey)?.key || months[0]?.key || 'all';
  }, [months]);

  const [selectedMonth, setSelectedMonth] = useState(null);
  const activeMonth = selectedMonth ?? defaultMonth;

  const filteredSessions = useMemo(
    () =>
      activeMonth === 'all'
        ? statusFilteredSessions
        : statusFilteredSessions.filter((session) => session.date && monthKey(new Date(session.date)) === activeMonth),
    [statusFilteredSessions, activeMonth]
  );

  const handleStatusChange = (status) => {
    setStatusFilter(status);
    setSelectedMonth(null);
  };

  const getCount = (status) => {
    if (!status) return Object.values(countsByStatus).reduce((a, b) => a + b, 0);
    return countsByStatus[status] || 0;
  };

  const countForMonth = (key) =>
    key === 'all'
      ? statusFilteredSessions.length
      : statusFilteredSessions.filter((session) => session.date && monthKey(new Date(session.date)) === key).length;

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={t('label_training_sessions')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('label_training_sessions') },
        ]}
        action={
          isCoach && (
              <Button
                variant="contained"
                startIcon={<Iconify icon="mingcute:add-line" />}
                onClick={() => go(paths.dashboard.trainingSessions.new)}
              >
                {t('label_new_session')}
              </Button>
          )
        }
        sx={{ mb: { xs: 3, md: 5 } }}
      />


      <Stack direction="row" useFlexGap spacing={1} alignItems="center" sx={{ mb: 3, flexWrap: 'wrap' }}>
        {isCoach &&
          STATUS_OPTIONS.map((opt) => (
            <Chip
              key={opt.value}
              label={`${t(opt.label)} (${getCount(opt.value)})`}
              variant={statusFilter === opt.value ? 'filled' : 'outlined'}
              onClick={() => handleStatusChange(opt.value)}
            />
          ))}
        {months.length > 0 && (
          <TextField
            select
            size="small"
            label={t('planning_month')}
            value={activeMonth}
            onChange={(event) => setSelectedMonth(event.target.value)}
            sx={{ width: 200, ml: { sm: 'auto' } }}
          >
            <MenuItem value="all">{`${t('all')} (${statusFilteredSessions.length})`}</MenuItem>
            {months.map((month) => (
              <MenuItem key={month.key} value={month.key}>
                {`${month.label} (${countForMonth(month.key)})`}
              </MenuItem>
            ))}
          </TextField>
        )}
      </Stack>

      {sessionsLoading && <LoadingScreen />}

      {sessionsError && (
        <EmptyContent filled title={t('label_session_load_error')} sx={{ py: 10 }} />
      )}

      {!sessionsLoading && !sessionsError && !filteredSessions.length && (
        <EmptyContent
          filled
          title={t('label_no_sessions')}
          description={isCoach ? t('label_create_first_session_hint') : t('label_no_approved_sessions_hint')}
          sx={{ py: 10 }}
        />
      )}

      <Box
        gap={3}
        display="grid"
        gridTemplateColumns={{ xs: 'repeat(1, 1fr)', sm: 'repeat(2, 1fr)', lg: 'repeat(3, 1fr)' }}
      >
        {filteredSessions.map((session) => (
          <Card
            key={session.id}
            sx={{ cursor: 'pointer' }}
            onClick={() => go(paths.dashboard.trainingSessions.details(session.id))}
          >
            <CardContent>
              <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1 }}>
                <Typography variant="subtitle1" noWrap>
                  {session.title}
                </Typography>
                <Label variant="soft" color={STATUS_COLOR[session.status]}>
                  {t(STATUS_OPTIONS.find((o) => o.value === session.status)?.label)}
                </Label>
              </Stack>

              <Stack spacing={0.5} sx={{ color: 'text.secondary', typography: 'body2' }}>
                <Stack direction="row" spacing={1} alignItems="center">
                  <Iconify icon="solar:calendar-bold" width={16} />
                  <span>{session.date ? fDate(session.date) : '-'}</span>
                </Stack>
                {session.teamGroup && (
                  <Stack direction="row" spacing={1} alignItems="center">
                    <Iconify icon="mdi:account-group" width={16} />
                    <span>{session.teamGroup}</span>
                  </Stack>
                )}
                <Stack direction="row" spacing={1} alignItems="center">
                  <Iconify icon="mdi:notebook-outline" width={16} />
                  <span>{`${session.exercises?.length || 0} ${t('label_exercises')}`}</span>
                </Stack>
                {authorNames[session.createdBy] && (
                  <Stack direction="row" spacing={1} alignItems="center">
                    <Iconify icon="mdi:account" width={16} />
                    <span>{authorNames[session.createdBy]}</span>
                  </Stack>
                )}
              </Stack>
            </CardContent>
          </Card>
        ))}
      </Box>

    </DashboardContent>
  );
}
