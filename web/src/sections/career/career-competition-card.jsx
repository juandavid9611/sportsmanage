import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import Tooltip from '@mui/material/Tooltip';
import TableRow from '@mui/material/TableRow';
import Accordion from '@mui/material/Accordion';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import Typography from '@mui/material/Typography';
import TableContainer from '@mui/material/TableContainer';
import AccordionDetails from '@mui/material/AccordionDetails';
import AccordionSummary from '@mui/material/AccordionSummary';

import { fDate } from 'src/utils/format-time';
import { scoreLabel, seasonsLabel } from 'src/utils/career-view';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

export const RESULT_COLOR = { win: 'success', draw: 'warning', loss: 'error' };

export function ResultLabel({ match }) {
  const { t } = useTranslation();
  if (!match.result) {
    return (
      <Typography variant="caption" sx={{ color: 'text.disabled' }}>
        {t('career_no_result')}
      </Typography>
    );
  }
  return (
    <Label variant="soft" color={RESULT_COLOR[match.result]}>
      {`${t(`career_result_${match.result}_short`)} ${scoreLabel(match)}`}
    </Label>
  );
}

function StatusLabel({ match }) {
  const { t } = useTranslation();
  if (match.lineupStatus === 'starter') return <Label color="success">{t('career_starter')}</Label>;
  if (match.lineupStatus === 'sub') return <Label color="info">{t('career_sub')}</Label>;
  if (match.calledUp) return <Label color="default">{t('career_called_up')}</Label>;
  return <Label color="default">{t('career_attended')}</Label>;
}

function MatchBadges({ match }) {
  const { t } = useTranslation();
  return (
    <Stack direction="row" spacing={0.5} justifyContent="center">
      {match.mvp && (
        <Tooltip title={t('career_mvp')}>
          <Iconify icon="solar:medal-ribbons-star-bold" width={18} sx={{ color: 'warning.main' }} />
        </Tooltip>
      )}
      {match.yellowCard && (
        <Tooltip title={t('career_yellow_card')}>
          <Box
            sx={{ width: 10, height: 14, borderRadius: 0.5, bgcolor: 'warning.main', mt: 0.25 }}
          />
        </Tooltip>
      )}
      {match.redCard && (
        <Tooltip title={t('career_red_card')}>
          <Box sx={{ width: 10, height: 14, borderRadius: 0.5, bgcolor: 'error.main', mt: 0.25 }} />
        </Tooltip>
      )}
    </Stack>
  );
}

function SummaryNumbers({ group, mode }) {
  const { t } = useTranslation();
  const tt = group.totals || {};
  const items =
    mode === 'coach'
      ? [
          [t('career_matches_coached_short'), tt.matches],
          [t('career_record_short'), `${tt.wins || 0}-${tt.draws || 0}-${tt.losses || 0}`],
        ]
      : [
          [t('career_played_short'), tt.matchesPlayed],
          [t('career_minutes_short'), tt.minutes],
          [t('career_goals_short'), tt.goals],
        ];
  return (
    <Stack direction="row" spacing={2} sx={{ flexShrink: 0 }}>
      {items.map(([label, value]) => (
        <Box key={label} sx={{ textAlign: 'center', minWidth: 36 }}>
          <Typography variant="subtitle2">{value ?? 0}</Typography>
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            {label}
          </Typography>
        </Box>
      ))}
    </Stack>
  );
}

// One competition of the career (or the "friendlies and loose matches" group), with its matches.
export function CareerCompetitionCard({ group, mode, defaultExpanded = false }) {
  const { t } = useTranslation();
  const isCoach = mode === 'coach';
  const title = group.name || t('career_no_competition');
  const season = seasonsLabel(group.totals);

  return (
    <Accordion defaultExpanded={defaultExpanded} disableGutters>
      <AccordionSummary expandIcon={<Iconify icon="eva:arrow-ios-downward-fill" />}>
        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          alignItems={{ xs: 'flex-start', sm: 'center' }}
          spacing={{ xs: 1, sm: 2 }}
          sx={{ width: 1, pr: 1, minWidth: 0 }}
        >
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Typography variant="subtitle1" noWrap>
              {title}
            </Typography>
            <Stack direction="row" spacing={0.75} sx={{ mt: 0.5, flexWrap: 'wrap', rowGap: 0.5 }}>
              {group.category && <Chip size="small" variant="soft" label={group.category} />}
              {group.workspaceName && (
                <Chip size="small" variant="outlined" label={group.workspaceName} />
              )}
              {season && <Chip size="small" variant="outlined" label={season} />}
              {!isCoach && group.number != null && (
                <Chip size="small" variant="soft" color="primary" label={`#${group.number}`} />
              )}
              {!isCoach && group.position && (
                <Chip size="small" variant="soft" label={group.position} />
              )}
            </Stack>
          </Box>
          <SummaryNumbers group={group} mode={mode} />
        </Stack>
      </AccordionSummary>

      <AccordionDetails sx={{ px: { xs: 0, sm: 2 } }}>
        {group.matches.length === 0 ? (
          <Typography variant="body2" sx={{ color: 'text.disabled', textAlign: 'center', py: 2 }}>
            {t('career_no_matches_in_competition')}
          </Typography>
        ) : (
          <TableContainer sx={{ overflowX: 'auto' }}>
            <Table size="small" sx={{ minWidth: isCoach ? 360 : 640 }}>
              <TableHead>
                <TableRow>
                  <TableCell>{t('career_col_date')}</TableCell>
                  <TableCell>{t('career_col_opponent')}</TableCell>
                  <TableCell align="center">{t('career_col_result')}</TableCell>
                  {!isCoach && (
                    <>
                      <TableCell align="center">{t('career_col_status')}</TableCell>
                      <TableCell align="center">{t('career_minutes_short')}</TableCell>
                      <TableCell align="center">{t('career_goals_short')}</TableCell>
                      <TableCell align="center">{t('career_assists_short')}</TableCell>
                      <TableCell align="center" />
                    </>
                  )}
                </TableRow>
              </TableHead>
              <TableBody>
                {group.matches.map((m) => (
                  <TableRow key={m.eventId} sx={{ opacity: !isCoach && !m.played ? 0.6 : 1 }}>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{fDate(m.startAt)}</TableCell>
                    <TableCell>
                      {m.opponent}
                      {m.category === 'friendly' && (
                        <Typography
                          component="span"
                          variant="caption"
                          sx={{ color: 'text.disabled', ml: 0.75 }}
                        >
                          {t('career_friendly')}
                        </Typography>
                      )}
                    </TableCell>
                    <TableCell align="center">
                      <ResultLabel match={m} />
                    </TableCell>
                    {!isCoach && (
                      <>
                        <TableCell align="center">
                          <StatusLabel match={m} />
                        </TableCell>
                        <TableCell align="center">{m.minutes || '-'}</TableCell>
                        <TableCell align="center">{m.goals || '-'}</TableCell>
                        <TableCell align="center">{m.assists || '-'}</TableCell>
                        <TableCell align="center">
                          <MatchBadges match={m} />
                        </TableCell>
                      </>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </AccordionDetails>
    </Accordion>
  );
}
