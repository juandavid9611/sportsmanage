import { useTranslation } from 'react-i18next';
import { useState, useEffect, useCallback } from 'react';

import Box from '@mui/material/Box';
import Tab from '@mui/material/Tab';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Tabs from '@mui/material/Tabs';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Avatar from '@mui/material/Avatar';
import Button from '@mui/material/Button';
import Skeleton from '@mui/material/Skeleton';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';

import { paths } from 'src/routes/paths';

import {
  careerCsv,
  seasonsLabel,
  careerFileName,
  careerSections,
  hasCoachCareer,
  hasPlayerCareer,
} from 'src/utils/career-view';

import { useGetUser } from 'src/actions/user';
import { useGetCareer } from 'src/actions/career';
import { DashboardContent } from 'src/layouts/dashboard';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useAuthContext } from 'src/auth/hooks';

import { CoachStats, PlayerStats } from '../career-stats';
import { CareerCompetitionCard } from '../career-competition-card';

// ----------------------------------------------------------------------

function download(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

function csvLabels(t) {
  return {
    noCompetition: t('career_no_competition'),
    starter: t('career_starter'),
    sub: t('career_sub'),
    calledUp: t('career_called_up'),
    notCalledUp: t('career_attended'),
    yes: t('career_yes'),
    results: {
      win: t('career_result_win_short'),
      draw: t('career_result_draw_short'),
      loss: t('career_result_loss_short'),
    },
    headers: {
      player: [
        t('career_col_competition'),
        t('career_col_category'),
        t('career_col_team'),
        t('career_col_date'),
        t('career_col_opponent'),
        t('career_col_score'),
        t('career_col_result'),
        t('career_col_status'),
        t('career_minutes'),
        t('career_goals'),
        t('career_assists'),
        t('career_mvp'),
        t('career_yellow_card'),
        t('career_red_card'),
      ],
      coach: [
        `${t('career_col_competition')} (${t('career_coach_short')})`,
        t('career_col_category'),
        t('career_col_team'),
        t('career_col_date'),
        t('career_col_opponent'),
        t('career_col_score'),
        t('career_col_result'),
      ],
    },
  };
}

function Hero({ person, career, actions }) {
  const { t } = useTranslation();
  const { player, coach } = careerSections(career);
  const workspaces = [...player.workspaces, ...coach.workspaces]
    .map((w) => w.name)
    .filter((name, i, all) => name && all.indexOf(name) === i);
  const seasons = seasonsLabel({
    seasons: [...(player.totals.seasons || []), ...(coach.totals.seasons || [])].sort(),
  });

  return (
    <Card sx={{ p: 3, mb: 3 }}>
      <Stack
        direction={{ xs: 'column', md: 'row' }}
        spacing={3}
        alignItems={{ xs: 'flex-start', md: 'center' }}
      >
        <Stack direction="row" spacing={2} alignItems="center" sx={{ flex: 1, minWidth: 0 }}>
          <Avatar
            src={person?.avatarUrl}
            alt={person?.name}
            sx={{ width: 72, height: 72, fontSize: 28 }}
          >
            {person?.name?.[0]}
          </Avatar>
          <Box sx={{ minWidth: 0 }}>
            <Typography variant="h5" noWrap>
              {person?.name || <Skeleton width={180} />}
            </Typography>
            <Stack direction="row" spacing={0.75} sx={{ mt: 1, flexWrap: 'wrap', rowGap: 0.75 }}>
              {person?.shirtNumber && (
                <Chip
                  size="small"
                  color="primary"
                  variant="soft"
                  label={`#${person.shirtNumber}`}
                />
              )}
              {hasPlayerCareer(career) && (
                <Chip size="small" variant="soft" label={t('career_role_player')} />
              )}
              {hasCoachCareer(career) && (
                <Chip size="small" variant="soft" color="success" label={t('career_role_coach')} />
              )}
              {workspaces.map((name) => (
                <Chip key={name} size="small" variant="outlined" label={name} />
              ))}
              {seasons && (
                <Chip
                  size="small"
                  variant="outlined"
                  icon={<Iconify icon="solar:calendar-bold" width={16} />}
                  label={seasons}
                />
              )}
            </Stack>
          </Box>
        </Stack>
        {actions}
      </Stack>
    </Card>
  );
}

function CompetitionList({ groups, mode }) {
  const { t } = useTranslation();
  if (!groups.length) {
    return (
      <Typography variant="body2" sx={{ color: 'text.disabled', textAlign: 'center', py: 4 }}>
        {t('career_no_competitions_yet')}
      </Typography>
    );
  }
  return (
    <Stack spacing={1.5}>
      {groups.map((g, i) => (
        <CareerCompetitionCard
          key={g.competitionId || 'none'}
          group={g}
          mode={mode}
          defaultExpanded={i === 0}
        />
      ))}
    </Stack>
  );
}

// ----------------------------------------------------------------------

// `userId` omitted = the signed-in user's own career.
export function CareerView({ userId }) {
  const { t } = useTranslation();
  const { user: authUser } = useAuthContext();
  const isOwn = !userId || userId === authUser?.id;
  const { career, careerLoading, careerError } = useGetCareer(isOwn ? null : userId);
  const { user: person } = useGetUser(isOwn ? authUser?.id : userId);

  const showPlayer = hasPlayerCareer(career);
  const showCoach = hasCoachCareer(career);
  const [pickedTab, setTab] = useState('player');
  useEffect(() => setTab('player'), [userId]); // a new person starts on the player tab
  // Derived, so a tab the person does not have never stays selected (e.g. coming from someone with both).
  const tab = (pickedTab === 'coach' && showCoach) || !showPlayer ? 'coach' : 'player';

  const [exporting, setExporting] = useState(false);
  const { player, coach } = careerSections(career);

  const handleExportPdf = useCallback(async () => {
    setExporting(true);
    try {
      const [{ pdf }, { CareerPdfDocument }] = await Promise.all([
        import('@react-pdf/renderer'),
        import('../career-pdf-document'),
      ]);
      const blob = await pdf(
        <CareerPdfDocument
          t={t}
          career={career}
          person={person}
          showPlayer={showPlayer || !showCoach}
          showCoach={showCoach}
        />
      ).toBlob();
      download(blob, careerFileName(person?.name, 'pdf'));
    } catch (error) {
      console.error(error);
      toast.error(t('label_pdf_export_error'));
    } finally {
      setExporting(false);
    }
  }, [career, person, showPlayer, showCoach, t]);

  const handleExportCsv = useCallback(() => {
    // BOM so Excel opens the accents correctly.
    const blob = new Blob([`\uFEFF${careerCsv(career, csvLabels(t))}`], {
      type: 'text/csv;charset=utf-8',
    });
    download(blob, careerFileName(person?.name, 'csv'));
  }, [career, person, t]);

  const empty = !careerLoading && !careerError && career && !showPlayer && !showCoach;

  return (
    <DashboardContent maxWidth="xl">
      <CustomBreadcrumbs
        heading={isOwn ? t('career_my_title') : t('career_title')}
        links={[
          { name: t('app'), href: paths.dashboard.root },
          ...(isOwn ? [] : [{ name: t('users'), href: paths.dashboard.admin.user.list }]),
          { name: person?.name || t('career_title') },
        ]}
        sx={{ mb: { xs: 3, md: 4 } }}
      />

      {careerError && (
        <EmptyContent
          filled
          title={careerError.status === 403 ? t('career_no_access_title') : t('career_error_title')}
          description={
            careerError.status === 403 ? t('career_no_access_body') : careerError.message
          }
          sx={{ py: 10 }}
        />
      )}

      {!careerError && (
        <>
          <Hero
            person={person}
            career={career}
            actions={
              <Stack
                direction={{ xs: 'column', sm: 'row' }}
                spacing={1.5}
                sx={{ width: { xs: 1, md: 'auto' } }}
              >
                <LoadingButton
                  variant="contained"
                  loading={exporting}
                  disabled={careerLoading || empty}
                  onClick={handleExportPdf}
                  startIcon={<Iconify icon="solar:file-download-bold" />}
                >
                  {t('career_export_pdf')}
                </LoadingButton>
                <Button
                  variant="soft"
                  disabled={careerLoading || empty}
                  onClick={handleExportCsv}
                  startIcon={<Iconify icon="solar:document-text-bold" />}
                >
                  {t('career_export_csv')}
                </Button>
              </Stack>
            }
          />

          {career?.scope?.kind === 'workspaces' && (
            <Alert severity="info" sx={{ mb: 3 }}>
              {t('career_scope_coach_note')}
            </Alert>
          )}

          {careerLoading && (
            <Stack spacing={2}>
              <Skeleton variant="rounded" height={160} />
              <Skeleton variant="rounded" height={240} />
            </Stack>
          )}

          {empty && (
            <EmptyContent
              filled
              title={t('career_empty_title')}
              description={t('career_empty_body')}
              sx={{ py: 10 }}
            />
          )}

          {!careerLoading && (showPlayer || showCoach) && (
            <>
              {showPlayer && showCoach && (
                <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 3 }}>
                  <Tab
                    value="player"
                    label={t('career_as_player')}
                    icon={<Iconify icon="solar:football-bold" width={20} />}
                    iconPosition="start"
                  />
                  <Tab
                    value="coach"
                    label={t('career_as_coach')}
                    icon={<Iconify icon="solar:whistle-bold" width={20} />}
                    iconPosition="start"
                  />
                </Tabs>
              )}

              {tab === 'player' && showPlayer && (
                <Stack spacing={3}>
                  <PlayerStats totals={player.totals} />
                  {player.totals.matchesWithResult > 0 && (
                    <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                      {t('career_player_record', {
                        wins: player.totals.wins,
                        draws: player.totals.draws,
                        losses: player.totals.losses,
                      })}
                    </Typography>
                  )}
                  <Typography variant="h6">{t('career_competitions_played')}</Typography>
                  <CompetitionList groups={player.competitions} mode="player" />
                </Stack>
              )}

              {tab === 'coach' && showCoach && (
                <Stack spacing={3}>
                  <CoachStats totals={coach.totals} />
                  <Typography variant="h6">{t('career_competitions_coached')}</Typography>
                  <CompetitionList groups={coach.competitions} mode="coach" />
                </Stack>
              )}
            </>
          )}

          {!careerLoading && career && (
            <Alert severity="info" variant="outlined" sx={{ mt: 4 }}>
              {t('career_data_note')}
            </Alert>
          )}
        </>
      )}
    </DashboardContent>
  );
}
