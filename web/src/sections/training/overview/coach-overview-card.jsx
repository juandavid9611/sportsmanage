import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import ButtonBase from '@mui/material/ButtonBase';
import Typography from '@mui/material/Typography';

import { fDate } from 'src/utils/format-time';
import { loadsOf, contentsOf, complianceOf, untouchedMoments } from 'src/utils/training-overview';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';

import { noon } from '../season/season-options';
import { LoadBars, LoadLegend } from '../load/load-bars';
import { ContentBars, contentLabel } from './content-bars';

// ----------------------------------------------------------------------

const STATE = {
  sent: { color: 'warning', icon: 'solar:clock-circle-bold' },
  missing: { color: 'error', icon: 'solar:close-circle-bold' },
  rejected: { color: 'info', icon: 'solar:pen-bold' },
  approved: { color: 'success', icon: 'solar:check-circle-bold' },
  not_due: { color: 'text.disabled', icon: 'solar:calendar-bold' },
};
// From this distance to the plan it is worth a look.
const FAR = 15;

const day = (monday) => fDate(noon(monday), 'D MMM');

function Block({ title, extra, children }) {
  return (
    <Stack spacing={1.5} sx={{ minWidth: 0 }}>
      <Stack direction="row" alignItems="center" useFlexGap spacing={1.5} sx={{ flexWrap: 'wrap' }}>
        <Typography variant="subtitle2" sx={{ flexGrow: 1 }}>
          {title}
        </Typography>
        {extra}
      </Stack>
      {children}
    </Stack>
  );
}

// One coach in one category: what they submitted, what they worked on and the load. `row`: see training-overview.js
export function CoachOverviewCard({ row, mondays, onWeek }) {
  const { t } = useTranslation();
  const compliance = complianceOf([row]);
  const contents = contentsOf(row);
  const moments = untouchedMoments(row);
  const loads = loadsOf(row, mondays);
  // The weeks before the first with a load say nothing.
  const first = loads?.findIndex((week) => week.planned !== null || week.real !== null);
  const noLoads = first === -1;
  const far = contents.enough
    ? contents.items.filter((item) => item.target !== null && item.target - item.share >= FAR)
    : [];

  const state = (week) => {
    const { color, icon } = STATE[week.state];
    return (
      <ButtonBase
        key={week.monday}
        disabled={!week.weekId}
        onClick={() => onWeek(week)}
        sx={{
          p: 1,
          gap: 0.25,
          width: 92,
          borderRadius: 1,
          flexDirection: 'column',
          bgcolor: (theme) => theme.palette.background.neutral,
          '&:hover': { bgcolor: 'action.hover' },
        }}
      >
        <Iconify icon={icon} sx={{ color: color === 'text.disabled' ? color : `${color}.main` }} />
        <Typography variant="caption" sx={{ fontWeight: 'fontWeightSemiBold' }}>
          {day(week.monday)}
        </Typography>
        <Typography variant="caption" sx={{ lineHeight: 1.2, color: 'text.secondary' }}>
          {t(`training_inbox_${week.state}`)}
        </Typography>
        {week.late && (
          <Typography variant="caption" sx={{ lineHeight: 1.2, color: 'error.main' }}>
            {t('training_week_late')}
          </Typography>
        )}
      </ButtonBase>
    );
  };

  return (
    <Card sx={{ p: { xs: 2, md: 3 } }}>
      <Stack direction="row" alignItems="center" useFlexGap spacing={1.5} sx={{ mb: 3, flexWrap: 'wrap' }}>
        <Box sx={{ flexGrow: 1 }}>
          <Typography variant="h6">{row.coachName || t('training_week_unknown_author')}</Typography>
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            {row.workspaceName}
          </Typography>
        </Box>
        {compliance.total > 0 && (
          <Label color={compliance.onTime === compliance.total ? 'success' : 'default'}>
            {t('training_overview_on_time_of', { count: compliance.onTime, total: compliance.total })}
          </Label>
        )}
      </Stack>

      <Box
        sx={{
          gap: 4,
          display: 'grid',
          gridTemplateColumns: { xs: 'minmax(0, 1fr)', lg: 'repeat(3, minmax(0, 1fr))' },
        }}
      >
        <Block title={t('training_overview_weeks')}>
          {row.weeks.length ? (
            <Stack direction="row" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
              {row.weeks.map(state)}
            </Stack>
          ) : (
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {t('training_overview_weeks_empty')}
            </Typography>
          )}
        </Block>

        <Block title={t('training_overview_contents')}>
          <ContentBars contents={contents} />
          {far.length > 0 && (
            <Typography variant="body2">
              {t('training_overview_below', { names: far.map((item) => t(contentLabel(item.name))).join(', ') })}
            </Typography>
          )}
          {moments?.length > 0 && (
            <Stack direction="row" alignItems="center" useFlexGap spacing={0.5} sx={{ flexWrap: 'wrap' }}>
              <Typography variant="body2" sx={{ mr: 0.5 }}>
                {t('training_overview_untouched')}
              </Typography>
              {moments.map((moment) => (
                <Label key={moment} color="warning">
                  {t(`task_moment_${moment}`)}
                </Label>
              ))}
            </Stack>
          )}
          {moments?.length === 0 && (
            <Typography variant="body2">{t('training_overview_all_touched')}</Typography>
          )}
        </Block>

        <Block title={t('training_overview_load')} extra={loads && !noLoads && <LoadLegend />}>
          {loads && !noLoads ? (
            <LoadBars
              height={100}
              fromTheEnd
              items={loads.slice(first).map((week) => ({ ...week, key: week.monday, label: day(week.monday) }))}
            />
          ) : (
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {t(loads ? 'training_overview_load_empty' : 'training_overview_load_simple')}
            </Typography>
          )}
        </Block>
      </Box>
    </Card>
  );
}
