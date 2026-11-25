import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import Tab from '@mui/material/Tab';
import Tabs from '@mui/material/Tabs';

import { orderBy } from 'src/utils/helper';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetClubEventViews } from 'src/actions/club-events';
import { useWorkspace } from 'src/workspace/workspace-provider';

import { Label } from 'src/components/label';
import { EmptyContent } from 'src/components/empty-content';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { ClubEventList } from '../club-event-list';
import { ClubEventSeasonStats } from '../club-event-season-stats';

// ----------------------------------------------------------------------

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

function getTs(clubEvent) {
  const s = clubEvent.available?.startDate;
  if (!s) return 0;
  const n = Number(s);
  return Number.isFinite(n) ? n : new Date(s).getTime();
}

// ----------------------------------------------------------------------

export function ClubEventListView() {
  const { t } = useTranslation();
  const { selectedWorkspace } = useWorkspace();
  const { clubEvents, clubEventsForbidden } = useGetClubEventViews({
    workspaceId: selectedWorkspace?.id,
    type: 'match',
  });

  // Derive available months from clubEvents, sorted newest first
  const months = useMemo(() => {
    const seen = new Map();
    clubEvents.forEach((clubEvent) => {
      const ts = getTs(clubEvent);
      if (!ts) return;
      const d = new Date(ts);
      const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
      if (!seen.has(key)) {
        seen.set(key, { key, label: `${t(MONTH_NAMES[d.getMonth()])} ${d.getFullYear()}` });
      }
    });
    return [...seen.values()].sort((a, b) => b.key.localeCompare(a.key));
  }, [clubEvents, t]);

  // Default to the current (or most recent) month
  const defaultMonth = useMemo(() => {
    const now = new Date();
    const currentKey = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
    return months.find((m) => m.key === currentKey)?.key || months[0]?.key || 'all';
  }, [months]);

  const [selectedMonth, setSelectedMonth] = useState(null);
  const activeMonth = selectedMonth ?? defaultMonth;

  const sorted = useMemo(() => {
    const filtered =
      activeMonth === 'all'
        ? clubEvents
        : clubEvents.filter((clubEvent) => {
            const ts = getTs(clubEvent);
            if (!ts) return false;
            const d = new Date(ts);
            const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
            return key === activeMonth;
          });

    const now = Date.now();
    const upcoming = orderBy(
      filtered.filter((clubEvent) => getTs(clubEvent) >= now),
      ['available.startDate'],
      ['asc']
    );
    const past = orderBy(
      filtered.filter((clubEvent) => getTs(clubEvent) < now),
      ['available.startDate'],
      ['desc']
    );
    return [...upcoming, ...past];
  }, [clubEvents, activeMonth]);

  const countFor = (key) =>
    key === 'all'
      ? clubEvents.length
      : clubEvents.filter((clubEvent) => {
          const ts = getTs(clubEvent);
          if (!ts) return false;
          const d = new Date(ts);
          return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}` === key;
        }).length;

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={t('label_matches')}
        links={[{ name: t('label_matches') }]}
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      <ClubEventSeasonStats clubEvents={clubEvents} />

      {months.length > 0 && (
        <Tabs
          value={activeMonth}
          onChange={(_, v) => setSelectedMonth(v)}
          variant="scrollable"
          scrollButtons="auto"
          sx={{ mb: 3, borderBottom: (theme) => `1px solid ${theme.palette.divider}` }}
        >
          <Tab
            value="all"
            label={
              <span>
                {t('all')}{' '}
                <Label color="default" sx={{ ml: 0.75 }}>
                  {clubEvents.length}
                </Label>
              </span>
            }
          />
          {months.map((m) => (
            <Tab
              key={m.key}
              value={m.key}
              label={
                <span>
                  {m.label}{' '}
                  <Label color="default" sx={{ ml: 0.75 }}>
                    {countFor(m.key)}
                  </Label>
                </span>
              }
            />
          ))}
        </Tabs>
      )}

      {!sorted.length && (
        <EmptyContent
          filled
          title={clubEventsForbidden ? t('label_events_forbidden') : undefined}
          sx={{ py: 10 }}
        />
      )}

      <ClubEventList clubEvents={sorted} />
    </DashboardContent>
  );
}
