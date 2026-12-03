import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Skeleton from '@mui/material/Skeleton';
import CardHeader from '@mui/material/CardHeader';
import Typography from '@mui/material/Typography';

import { RouterLink } from 'src/routes/components';

import { careerSections, hasCoachCareer, hasPlayerCareer } from 'src/utils/career-view';

import { useGetCareer } from 'src/actions/career';

import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

function Numbers({ items }) {
  return (
    <Box
      sx={{
        display: 'grid',
        gridTemplateColumns: `repeat(${items.length}, 1fr)`,
        textAlign: 'center',
      }}
    >
      {items.map(([label, value]) => (
        <Box key={label}>
          <Typography variant="h6">{value ?? 0}</Typography>
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            {label}
          </Typography>
        </Box>
      ))}
    </Box>
  );
}

// The player's/coach's "card": the headline numbers of their career on the profile, with a link to the full page.
// `userId` omitted = the signed-in user. Hidden when the career cannot be read (no access, not a club account).
export function CareerSummaryCard({ userId, href, sx }) {
  const { t } = useTranslation();
  const { career, careerLoading, careerError } = useGetCareer(userId);

  if (careerError) return null;

  const { player, coach } = careerSections(career);
  const showPlayer = hasPlayerCareer(career);
  const showCoach = hasCoachCareer(career);

  return (
    <Card sx={sx}>
      <CardHeader
        title={t('career_title')}
        avatar={<Iconify icon="solar:cup-star-bold" width={28} sx={{ color: 'warning.main' }} />}
        sx={{ pb: 2 }}
      />
      <Stack spacing={2} sx={{ px: 3, pb: 3 }}>
        {careerLoading && <Skeleton variant="rounded" height={56} />}

        {!careerLoading && !showPlayer && !showCoach && (
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            {t('career_summary_empty')}
          </Typography>
        )}

        {showPlayer && (
          <Box>
            <Typography variant="overline" sx={{ color: 'text.disabled' }}>
              {t('career_as_player')}
            </Typography>
            <Numbers
              items={[
                [t('career_competitions'), player.totals.competitions],
                [t('career_played_short'), player.totals.matchesPlayed],
                [t('career_minutes_short'), player.totals.minutes],
                [t('career_goals_short'), player.totals.goals],
              ]}
            />
          </Box>
        )}

        {showPlayer && showCoach && <Divider sx={{ borderStyle: 'dashed' }} />}

        {showCoach && (
          <Box>
            <Typography variant="overline" sx={{ color: 'text.disabled' }}>
              {t('career_as_coach')}
            </Typography>
            <Numbers
              items={[
                [t('career_matches_coached_short'), coach.totals.matches],
                [t('career_result_win_short'), coach.totals.wins],
                [t('career_result_draw_short'), coach.totals.draws],
                [t('career_result_loss_short'), coach.totals.losses],
              ]}
            />
          </Box>
        )}

        <Button
          component={RouterLink}
          href={href}
          variant="soft"
          endIcon={<Iconify icon="eva:arrow-ios-forward-fill" />}
        >
          {t('career_view_full')}
        </Button>
      </Stack>
    </Card>
  );
}
