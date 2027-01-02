import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, useNavigate } from 'react-router-dom';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Collapse from '@mui/material/Collapse';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import CardActionArea from '@mui/material/CardActionArea';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';
import { RouterLink } from 'src/routes/components';

import { localDay } from 'src/utils/training-week';
import { weeksOf, seasonAt, checkSeason } from 'src/utils/training-season';
import { getWeekAccess, isTrainingStaff } from 'src/utils/training-session-access';

import { useGetUsers } from 'src/actions/user';
import { useGetWeeks } from 'src/actions/microcycles';
import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetTrainingSettings } from 'src/actions/training-sessions';
import { deleteSeason, useGetSeasons, useGetSeasonMatches } from 'src/actions/season-plans';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useAuthContext } from 'src/auth/hooks';

import { useTrail, weekHref } from '../use-trail';
import { STATUS_COLOR } from '../week/week-options';
import { LevelHeader } from '../season/level-header';
import { NextStepCard } from '../season/next-step-card';
import { useTrainingPdf } from '../pdf/use-training-pdf';
import { SeasonHistory } from '../season/season-history';
import { SeasonActions } from '../season/season-actions';
import { SeasonTimeline } from '../season/season-timeline';
import { hasSummary, SeasonSummary } from '../season/season-summary';
import { blockRange, BLOCK_COLOR, mesocycleName } from '../season/season-options';

// ----------------------------------------------------------------------

const routes = paths.dashboard.trainingSessions;

// The seasons of the category. `id`: the one in the address; without it, the current one of whoever looks.
export function SeasonView({ id }) {
  const { t } = useTranslation();
  const router = useRouter();
  const { user } = useAuthContext();
  const { selectedWorkspace, workspaceRole } = useWorkspace();
  const workspaceId = selectedWorkspace?.id;
  const isStaff = isTrainingStaff(workspaceRole);
  const trail = useTrail();
  const { seasons, seasonsLoading, seasonsError } = useGetSeasons(isStaff ? workspaceId : null);
  const { users } = useGetUsers(selectedWorkspace);

  if (!selectedWorkspace || !workspaceRole) return <LoadingScreen />;
  if (!isStaff) return <Navigate to={routes.list} replace />;

  const today = localDay(Date.now());
  const mine = seasons.filter((item) => item.createdBy === user?.id);
  const plan = id
    ? seasons.find((item) => item.id === id)
    : seasonAt(seasons, user?.id, today) || mine[0] || seasons[0];
  const authorName = (userId) =>
    users.find((item) => item.id === userId)?.name || t('training_week_unknown_author');

  return (
    <DashboardContent maxWidth="xl">
      <CustomBreadcrumbs
        heading={t('season_title')}
        links={trail.links(t('season_title'))}
        action={
          seasons.length > 0 && (
            <Button
              component={RouterLink}
              href={routes.newSeason}
              variant={mine.length ? 'soft' : 'contained'}
              startIcon={<Iconify icon="mingcute:add-line" />}
            >
              {t('season_new')}
            </Button>
          )
        }
        sx={{ mb: 3 }}
      />

      {seasonsLoading && <LoadingScreen />}
      {seasonsError && <Alert severity="error">{t('season_load_error')}</Alert>}

      {!seasonsLoading && !seasonsError && !plan && (
        <EmptyContent
          filled
          title={t(id ? 'season_not_found' : 'season_empty')}
          description={id ? undefined : t('season_empty_hint')}
          action={
            <Button
              component={RouterLink}
              href={id ? routes.season : routes.newSeason}
              variant="contained"
              sx={{ mt: 3 }}
            >
              {t(id ? 'season_title' : 'season_new')}
            </Button>
          }
          sx={{ py: 10 }}
        />
      )}

      {plan && (
        <Stack spacing={3}>
          {seasons.length > 1 && (
            <TextField
              select
              size="small"
              label={t('season_title')}
              value={plan.id}
              onChange={(event) => router.push(routes.seasonDetails(event.target.value))}
              sx={{ maxWidth: 480 }}
            >
              {seasons.map((item) => (
                <MenuItem key={item.id} value={item.id}>
                  {`${item.name} · ${authorName(item.createdBy)}`}
                </MenuItem>
              ))}
            </TextField>
          )}
          <Season
            key={plan.id}
            plan={plan}
            role={workspaceRole}
            userId={user?.id}
            workspaceId={workspaceId}
            authorName={authorName(plan.createdBy)}
          />
        </Stack>
      )}
    </DashboardContent>
  );
}

// ----------------------------------------------------------------------

function Season({ plan, role, userId, workspaceId, authorName }) {
  const { t } = useTranslation();
  const router = useRouter();
  const navigate = useNavigate();
  const { to } = useTrail([{ name: t('season_title'), href: routes.season }]);
  const stateFor = (href) => to(href, { name: plan.name, href: routes.seasonDetails(plan.id) });
  const go = (href) => navigate(href, { state: stateFor(href) });
  const { settings } = useGetTrainingSettings({ id: workspaceId }, true);
  const { matches } = useGetSeasonMatches(workspaceId, plan.startDate, plan.endDate);
  const { weeks: allWeeks, weeksLoading } = useGetWeeks(workspaceId, plan.startDate, plan.endDate);
  const { exporting, exportSeason } = useTrainingPdf();
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);

  const isAuthor = plan.createdBy === userId;
  // Open for who has to review it.
  const [open, setOpen] = useState(plan.status === 'sent' && !isAuthor);
  const weeks = allWeeks.filter((week) => week.createdBy === plan.createdBy);
  const { canEdit } = getWeekAccess(plan, { role, userId });
  const neverSubmitted = ![plan, ...plan.mesocycles].some((part) => part.submittedAt);

  const handleDelete = async () => {
    setBusy(true);
    try {
      await deleteSeason(plan.id, workspaceId);
      toast.success(t('season_deleted'));
      router.push(routes.season);
    } catch (error) {
      console.error(error);
      toast.error(t('training_week_action_error'));
      setBusy(false);
    }
  };

  return (
    <Stack spacing={3}>
      {isAuthor && !weeksLoading && <NextStepCard stateFor={stateFor} plan={plan} weeks={weeks} />}

      <Card sx={{ p: { xs: 2, md: 3 } }}>
        <Stack spacing={2}>
          <LevelHeader level="macro" />
          <Stack
            direction="row"
            alignItems="center"
            useFlexGap
            spacing={1}
            sx={{ flexWrap: 'wrap' }}
          >
            <Typography variant="h5">{plan.name}</Typography>
            <Label color={STATUS_COLOR[plan.status]}>
              {t(`training_week_status_${plan.status}`)}
            </Label>
            {plan.version > 1 && (
              <Label variant="outlined">
                {t('training_week_version', { count: plan.version })}
              </Label>
            )}
          </Stack>
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            {[blockRange(plan), authorName, plan.stage && t(`season_stage_${plan.stage}`)]
              .filter(Boolean)
              .join(' · ')}
          </Typography>

          <SeasonTimeline
            plan={plan}
            weeks={weeks}
            matches={matches}
            showLoads={plan.stage !== 'initiation'}
            onMesocycle={(block) => go(routes.mesocycle(plan.id, block.id))}
            onWeek={(week) =>
              go(weekHref(week.startDate, week.id))
            }
          />

          <Stack direction="row" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
            {canEdit && (
              <Button
                size="small"
                variant="soft"
                component={RouterLink}
                href={routes.editSeason(plan.id)}
                startIcon={<Iconify icon="solar:pen-bold" />}
              >
                {t('season_edit')}
              </Button>
            )}
            <LoadingButton
              size="small"
              variant="soft"
              color="inherit"
              loading={exporting}
              startIcon={<Iconify icon="solar:file-download-bold" />}
              onClick={() => exportSeason(plan, matches, authorName)}
            >
              {t('season_pdf')}
            </LoadingButton>
            {canEdit && neverSubmitted && (
              <Button size="small" variant="soft" color="error" onClick={() => setDeleting(true)}>
                {t('season_delete')}
              </Button>
            )}
          </Stack>

          <SeasonActions
            plan={plan}
            checks={checkSeason(plan)}
            workspaceId={workspaceId}
            role={role}
            userId={userId}
            settings={settings}
          />

          {hasSummary(plan) && (
            <div>
              <Button
                size="small"
                color="inherit"
                aria-expanded={open}
                endIcon={<Iconify icon={open ? 'eva:arrow-ios-upward-fill' : 'eva:arrow-ios-downward-fill'} />}
                onClick={() => setOpen(!open)}
              >
                {t(open ? 'season_hide_summary' : 'season_see_summary')}
              </Button>
              <Collapse in={open} unmountOnExit>
                <Box sx={{ pt: 2 }}>
                  <SeasonSummary plan={plan} />
                </Box>
              </Collapse>
            </div>
          )}
        </Stack>
      </Card>

      {plan.mesocycles.length > 0 && <LevelHeader level="meso" count={plan.mesocycles.length} />}
      {plan.mesocycles.length > 0 && (
        <Box
          sx={{
            gap: 2,
            display: 'grid',
            gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', lg: 'repeat(3, 1fr)' },
          }}
        >
          {plan.mesocycles.map((block, index) => (
            <MesocycleCard
              key={block.id}
              block={block}
              position={t('season_mesocycle_position', { count: index + 1, total: plan.mesocycles.length })}
              weeks={weeks}
              href={routes.mesocycle(plan.id, block.id)}
              state={stateFor(routes.mesocycle(plan.id, block.id))}
            />
          ))}
        </Box>
      )}

      <SeasonHistory plan={plan} workspaceId={workspaceId} />

      <ConfirmDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        title={t('season_delete')}
        content={t('season_delete_confirm')}
        action={
          <LoadingButton variant="contained" color="error" loading={busy} onClick={handleDelete}>
            {t('delete')}
          </LoadingButton>
        }
      />
    </Stack>
  );
}

function MesocycleCard({ state, block, position, weeks, href }) {
  const { t } = useTranslation();
  const own = weeksOf(block.startDate, block.endDate);
  const planned = own.filter((week) =>
    weeks.some((item) => item.startDate <= week.endDate && item.endDate >= week.startDate)
  ).length;
  return (
    <Card sx={{ borderTop: (theme) => `solid 6px ${theme.palette[BLOCK_COLOR[block.type]].light}` }}>
      <CardActionArea component={RouterLink} href={href} state={state} sx={{ p: 2, height: 1 }}>
        <Stack spacing={1} sx={{ height: 1 }}>
          <Typography variant="overline" sx={{ color: 'text.secondary' }}>
            {position}
          </Typography>
          <Stack direction="row" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
            <Label color={BLOCK_COLOR[block.type]}>{t(`season_mesocycle_${block.type}`)}</Label>
            <Label color={STATUS_COLOR[block.status]}>{t(`season_status_${block.status}`)}</Label>
          </Stack>
          <Typography variant="subtitle1">{mesocycleName(block, t)}</Typography>
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            {`${blockRange(block)} · ${t('season_weeks_planned', { count: planned, total: own.length })}`}
          </Typography>
          <Typography
            variant="body2"
            sx={{
              overflow: 'hidden',
              WebkitLineClamp: 2,
              display: '-webkit-box',
              WebkitBoxOrient: 'vertical',
              color: block.objective ? 'text.primary' : 'text.disabled',
            }}
          >
            {block.objective || t('season_mesocycle_empty')}
          </Typography>
        </Stack>
      </CardActionArea>
    </Card>
  );
}
