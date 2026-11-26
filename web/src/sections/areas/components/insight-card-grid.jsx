import { useTranslation } from 'react-i18next';

import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Skeleton from '@mui/material/Skeleton';
import Grid from '@mui/material/Unstable_Grid2';
import LoadingButton from '@mui/lab/LoadingButton';

import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';

import { InsightStatsCard } from './insight-stats-card';
import { InsightRankingCard } from './insight-ranking-card';
import { errorKind, ERROR_LOCALE_KEYS } from '../insight-cards';

// ----------------------------------------------------------------------
// The cards of one insights request: skeletons while loading, one empty state per error class
// (403 / 404-503 / other), an empty state when the server sent no card, else the cards in a grid
// (stats xs 12 / md 6 / lg 4, rankings md 6).

export function InsightCardGrid({ cards, loading, error, status, onRetry, retrying, skeletons = 3 }) {
  const { t } = useTranslation();

  if (loading) {
    return (
      <Grid container spacing={3}>
        {Array.from({ length: skeletons }, (_, index) => (
          <Grid key={index} xs={12} md={6} lg={4}>
            <Card sx={{ p: 3 }}>
              <Stack spacing={2}>
                <Skeleton variant="text" width="50%" />
                <Skeleton variant="rounded" height={72} />
              </Stack>
            </Card>
          </Grid>
        ))}
      </Grid>
    );
  }

  if (error) {
    const kind = errorKind(status);
    return (
      <EmptyContent
        filled
        title={t(ERROR_LOCALE_KEYS[kind])}
        action={
          kind === 'generic' && onRetry ? (
            <LoadingButton
              variant="soft"
              color="inherit"
              loading={!!retrying}
              onClick={onRetry}
              startIcon={<Iconify icon="solar:restart-bold" />}
              sx={{ mt: 2 }}
            >
              {t('insight_retry')}
            </LoadingButton>
          ) : null
        }
        sx={{ py: 6 }}
      />
    );
  }

  if (!cards.length) {
    return <EmptyContent filled title={t('insight_empty')} sx={{ py: 6 }} />;
  }

  return (
    <Grid container spacing={3}>
      {cards.map((card) =>
        card.kind === 'ranking' ? (
          <Grid key={card.id} xs={12} md={6}>
            <InsightRankingCard card={card} />
          </Grid>
        ) : (
          <Grid key={card.id} xs={12} md={6} lg={4}>
            <InsightStatsCard card={card} />
          </Grid>
        )
      )}
    </Grid>
  );
}
