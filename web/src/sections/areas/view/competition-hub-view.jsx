import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Skeleton from '@mui/material/Skeleton';
import Grid from '@mui/material/Unstable_Grid2';
import Typography from '@mui/material/Typography';
import CardActionArea from '@mui/material/CardActionArea';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { useGetInsights } from 'src/actions/insights';
import { DashboardContent } from 'src/layouts/dashboard';
import { COMPETENCIA_LINKS } from 'src/layouts/nav-areas';
import { useWorkspace } from 'src/workspace/workspace-provider';
import {
  useGetEngagementTournaments,
  useGetEngagementTournamentsForUser,
} from 'src/actions/engagement';

import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useAuthContext } from 'src/auth/hooks';

import { useInsightCards } from '../use-insight-cards';
import { PreviewBanner, InsightCardGrid } from '../components';

// ----------------------------------------------------------------------
// Competencia hub (plan 3.2, D3): the competitive strip (same request as Panel deportivo, so SWR serves it
// from cache), the club's competitions ("Torneos del Club", each opening that screen) and a button to the
// full match list (friendlies and matches outside any competition included).
//
// The competition list follows the destination screen (ClubTournamentsView): admins and coaches of the
// selected category see its competitions, everyone else the ones they are on the roster of.

const STRIP_CARDS = ['team_record', 'player'];

export function CompetitionHubView() {
  const { t } = useTranslation();
  const { user } = useAuthContext();
  const { selectedWorkspace, workspaceRole, workspacesLoading } = useWorkspace();
  const workspaceId = selectedWorkspace?.id;
  const canManage = workspaceRole === 'admin' || workspaceRole === 'coach';

  const competitive = useGetInsights('competitive', { days: 90 });
  const strip = useInsightCards(competitive.insights).filter((card) =>
    STRIP_CARDS.includes(card.id)
  );

  const club = useGetEngagementTournaments(canManage ? workspaceId : null);
  const mine = useGetEngagementTournamentsForUser(canManage ? null : user?.id, workspaceId);

  const tournaments = canManage ? club.tournaments : mine.entries.map((entry) => entry.tournament);
  // Skeletons only while something is really loading: no workspace once the list loaded = nothing to show.
  const tournamentsLoading =
    !!workspacesLoading ||
    (!!workspaceId && (canManage ? club.tournamentsLoading : mine.entriesLoading));
  // The player hook (actions/engagement.js, owned by the fold-in) exposes no error; the club one does.
  const tournamentsError = canManage && !!club.tournamentsError;

  return (
    <DashboardContent maxWidth={false}>
      <CustomBreadcrumbs
        heading={t('nav_competition')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('nav_sports_panel'), href: paths.dashboard.areas.sports },
          { name: t('nav_competition') },
        ]}
        action={
          <Button
            component={RouterLink}
            href={COMPETENCIA_LINKS.matches}
            variant="contained"
            startIcon={<Iconify icon="solar:football-bold-duotone" />}
          >
            {t('label_all_matches')}
          </Button>
        }
        sx={{ mb: { xs: 3, md: 4 } }}
      />

      <PreviewBanner />

      <Stack spacing={5}>
        <InsightCardGrid
          cards={strip}
          loading={competitive.insightsLoading}
          error={competitive.insightsError}
          status={competitive.insightsStatus}
          onRetry={competitive.insightsRetry}
          retrying={competitive.insightsValidating}
          skeletons={1}
        />

        <Stack spacing={2}>
          <Typography variant="h6">{t('label_club_tournaments')}</Typography>

          {tournamentsLoading && (
            <Grid container spacing={3}>
              {[0, 1, 2].map((index) => (
                <Grid key={index} xs={12} sm={6} lg={4}>
                  <Skeleton variant="rounded" height={88} />
                </Grid>
              ))}
            </Grid>
          )}

          {!tournamentsLoading && tournamentsError && (
            <EmptyContent filled title={t('label_competition_hub_error')} sx={{ py: 6 }} />
          )}

          {!tournamentsLoading && !tournamentsError && !tournaments.length && (
            <EmptyContent filled title={t('label_competition_hub_empty')} sx={{ py: 6 }} />
          )}

          {!tournamentsLoading && !tournamentsError && !!tournaments.length && (
            <Grid container spacing={3}>
              {tournaments.map((tournament) => (
                <Grid key={tournament.id} xs={12} sm={6} lg={4}>
                  <Card sx={{ height: 1 }}>
                    <CardActionArea
                      component={RouterLink}
                      // The `?competition=<id>` preselect comes with W2 (after the fold-in web work).
                      href={COMPETENCIA_LINKS.tournaments}
                      sx={{ p: 3, height: 1 }}
                    >
                      <Stack direction="row" spacing={2} alignItems="center">
                        <Iconify icon="solar:cup-star-bold-duotone" width={32} />
                        <Box sx={{ minWidth: 0, flexGrow: 1 }}>
                          <Typography variant="subtitle1" noWrap>
                            {tournament.name}
                          </Typography>
                          {tournament.category && (
                            <Typography variant="body2" sx={{ color: 'text.secondary' }} noWrap>
                              {tournament.category}
                            </Typography>
                          )}
                        </Box>
                        <Iconify icon="eva:arrow-ios-forward-fill" />
                      </Stack>
                    </CardActionArea>
                  </Card>
                </Grid>
              ))}
            </Grid>
          )}
        </Stack>
      </Stack>
    </DashboardContent>
  );
}
