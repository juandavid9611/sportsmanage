import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Typography from '@mui/material/Typography';

import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

function StatTile({ icon, label, value, color = 'text.primary' }) {
  return (
    <Card
      sx={{
        p: 2,
        boxShadow: 'none',
        bgcolor: (theme) => theme.palette.background.neutral,
        display: 'flex',
        alignItems: 'center',
        gap: 1.5,
        minWidth: 0,
      }}
    >
      <Iconify icon={icon} width={28} sx={{ color, flexShrink: 0 }} />
      <Box sx={{ minWidth: 0 }}>
        <Typography variant="h5" sx={{ lineHeight: 1.2 }}>
          {value ?? 0}
        </Typography>
        <Typography variant="caption" noWrap sx={{ color: 'text.secondary', display: 'block' }}>
          {label}
        </Typography>
      </Box>
    </Card>
  );
}

function Grid({ children }) {
  return (
    <Box
      sx={{
        display: 'grid',
        gap: 2,
        gridTemplateColumns: { xs: 'repeat(2, 1fr)', sm: 'repeat(3, 1fr)', md: 'repeat(5, 1fr)' },
      }}
    >
      {children}
    </Box>
  );
}

export function PlayerStats({ totals: tt = {} }) {
  const { t } = useTranslation();
  return (
    <Grid>
      <StatTile
        icon="solar:cup-star-bold"
        color="warning.main"
        label={t('career_competitions')}
        value={tt.competitions}
      />
      <StatTile
        icon="solar:football-bold"
        color="primary.main"
        label={t('career_matches_played')}
        value={tt.matchesPlayed}
      />
      <StatTile
        icon="solar:clipboard-check-bold"
        color="info.main"
        label={t('career_call_ups')}
        value={tt.calledUp}
      />
      <StatTile
        icon="solar:star-bold"
        color="success.main"
        label={t('career_starts')}
        value={tt.starts}
      />
      <StatTile
        icon="solar:clock-circle-bold"
        color="info.main"
        label={t('career_minutes')}
        value={tt.minutes}
      />
      <StatTile
        icon="solar:football-bold-duotone"
        color="success.main"
        label={t('career_goals')}
        value={tt.goals}
      />
      <StatTile
        icon="solar:hand-shake-bold"
        color="primary.main"
        label={t('career_assists')}
        value={tt.assists}
      />
      <StatTile
        icon="solar:medal-ribbons-star-bold"
        color="warning.main"
        label={t('career_mvp')}
        value={tt.mvp}
      />
      <StatTile
        icon="solar:card-bold-duotone"
        color="warning.main"
        label={t('career_yellow_cards')}
        value={tt.yellowCards}
      />
      <StatTile
        icon="solar:card-bold-duotone"
        color="error.main"
        label={t('career_red_cards')}
        value={tt.redCards}
      />
    </Grid>
  );
}

export function CoachStats({ totals: tt = {} }) {
  const { t } = useTranslation();
  return (
    <Grid>
      <StatTile
        icon="solar:cup-star-bold"
        color="warning.main"
        label={t('career_competitions')}
        value={tt.competitions}
      />
      <StatTile
        icon="solar:whistle-bold"
        color="primary.main"
        label={t('career_matches_coached')}
        value={tt.matches}
      />
      <StatTile
        icon="solar:like-bold"
        color="success.main"
        label={t('career_wins')}
        value={tt.wins}
      />
      <StatTile
        icon="solar:scale-bold"
        color="warning.main"
        label={t('career_draws')}
        value={tt.draws}
      />
      <StatTile
        icon="solar:dislike-bold"
        color="error.main"
        label={t('career_losses')}
        value={tt.losses}
      />
      <StatTile
        icon="solar:football-bold"
        color="success.main"
        label={t('career_goals_for')}
        value={tt.goalsFor}
      />
      <StatTile
        icon="solar:shield-warning-bold"
        color="error.main"
        label={t('career_goals_against')}
        value={tt.goalsAgainst}
      />
      <StatTile
        icon="solar:chart-bold-duotone"
        color="info.main"
        label={t('career_points_pct')}
        value={`${tt.pointsPct || 0}%`}
      />
      <StatTile
        icon="solar:graph-up-bold"
        color="success.main"
        label={t('career_win_pct')}
        value={`${tt.winPct || 0}%`}
      />
      <StatTile
        icon="solar:clipboard-list-bold"
        color="text.secondary"
        label={t('career_matches_with_result')}
        value={tt.matchesWithResult}
      />
    </Grid>
  );
}
