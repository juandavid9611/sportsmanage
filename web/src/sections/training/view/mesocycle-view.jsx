import { mutate } from 'swr';
import { useState } from 'react';
import { Navigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Slider from '@mui/material/Slider';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { localDay } from 'src/utils/training-week';
import { fDateRangeShortLabel } from 'src/utils/format-time';
import { getWeekAccess, isTrainingStaff } from 'src/utils/training-session-access';
import {
  weeksOf,
  CONTENTS,
  contentTotal,
  suggestLoads,
  checkMesocycle,
} from 'src/utils/training-season';

import { useGetWeeks } from 'src/actions/microcycles';
import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetTrainingSettings } from 'src/actions/training-sessions';
import {
  useGetSeason,
  updateMesocycle,
  evaluateMesocycle,
  useGetSeasonMatches,
} from 'src/actions/season-plans';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useAuthContext } from 'src/auth/hooks';

import { useTrail, weekHref } from '../use-trail';
import { useAutosave } from '../plan/use-autosave';
import { SeasonHistory } from '../season/season-history';
import { WeekTrainings } from '../season/week-trainings';
import { SeasonActions } from '../season/season-actions';
import { LOADS, STATUS_COLOR } from '../week/week-options';
import { SaveState, SaveProblem } from '../plan/save-state';
import { noon, BLOCK_COLOR, mesocycleName } from '../season/season-options';

// ----------------------------------------------------------------------

const routes = paths.dashboard.trainingSessions;
const rangeText = (block) => fDateRangeShortLabel(noon(block.startDate), noon(block.endDate), true);

export function MesocycleView({ planId, mesocycleId }) {
  const { t } = useTranslation();
  const { user } = useAuthContext();
  const { selectedWorkspace, workspaceRole } = useWorkspace();
  const isStaff = isTrainingStaff(workspaceRole);
  const { plan, planLoading, planError } = useGetSeason(
    isStaff ? selectedWorkspace?.id : null,
    planId
  );

  const trail = useTrail([
    { name: t('season_title'), href: routes.season },
    ...(plan ? [{ name: plan.name, href: routes.seasonDetails(plan.id) }] : []),
  ]);

  if (!selectedWorkspace || !workspaceRole || planLoading) return <LoadingScreen />;
  if (!isStaff) return <Navigate to={routes.list} replace />;

  const block = plan?.mesocycles.find((item) => item.id === mesocycleId);
  const title = block ? mesocycleName(block, t) : t('season_mesocycle');
  return (
    <DashboardContent maxWidth="lg">
      <CustomBreadcrumbs
        heading={title}
        links={trail.links(title)}
        sx={{ mb: 3 }}
      />
      {planError || !block ? (
        <Alert severity="error">{t('season_not_found')}</Alert>
      ) : (
        <Mesocycle
          stateFor={(href) => trail.to(href, { name: title, href: routes.mesocycle(planId, mesocycleId) })}
          key={block.id}
          plan={plan}
          block={block}
          role={workspaceRole}
          userId={user?.id}
          workspaceId={selectedWorkspace.id}
        />
      )}
    </DashboardContent>
  );
}

// ----------------------------------------------------------------------

function Mesocycle({ stateFor, plan, block, role, userId, workspaceId }) {
  const { t } = useTranslation();
  const { settings } = useGetTrainingSettings({ id: workspaceId }, true);
  const { matches } = useGetSeasonMatches(workspaceId, plan.startDate, plan.endDate);
  const { weeks: allWeeks } = useGetWeeks(workspaceId, block.startDate, block.endDate);

  const detailsOf = (source) => {
    const { objective, objectiveIds, principles, content, loads } = source.mesocycles.find(
      (item) => item.id === block.id
    );
    return { objective, objectiveIds, principles, content, loads };
  };
  const { form, state, change, flush, reset } = useAutosave({
    source: plan,
    formOf: detailsOf,
    save: (next, updatedAt) =>
      updateMesocycle(plan.id, block.id, { ...next, updatedAt }, workspaceId),
  });

  const isAuthor = plan.createdBy === userId;
  const { canEdit } = getWeekAccess(
    { status: block.status, createdBy: plan.createdBy },
    { role, userId }
  );
  const simple = plan.stage === 'initiation'; // no loads with the youngest
  const weeks = weeksOf(block.startDate, block.endDate);
  const total = contentTotal(form.content);
  const objectives = plan.objectives.filter((item) => item.text.trim());

  const handleReload = () =>
    mutate((key) => typeof key === 'string' && key.includes(`${plan.id}?`)).then((all) =>
      reset(all.find((item) => item?.id === plan.id) || plan)
    );

  const toggleObjective = (id) =>
    change({
      objectiveIds: form.objectiveIds.includes(id)
        ? form.objectiveIds.filter((item) => item !== id)
        : [...form.objectiveIds, id],
    });

  const setLoad = (index, load) =>
    change({ loads: weeks.map((_, i) => (i === index ? load : form.loads[i] || null)) });

  const text = (name, label, hint) => (
    <TextField
      multiline
      minRows={2}
      disabled={!canEdit}
      label={t(label)}
      helperText={canEdit && hint && t(hint)}
      value={form[name]}
      onChange={(event) => change({ [name]: event.target.value })}
      inputProps={{ maxLength: 2000 }}
    />
  );

  return (
    <Stack spacing={3}>
      <Card sx={{ p: { xs: 2, md: 3 } }}>
        <Stack spacing={3}>
          <Typography variant="overline" sx={{ color: 'text.secondary' }}>
            {`${t('season_mesocycle_position', {
              count: plan.mesocycles.indexOf(block) + 1,
              total: plan.mesocycles.length,
            })} · ${t('season_macrocycle')}: ${plan.name}`}
          </Typography>
          <Stack
            direction="row"
            alignItems="center"
            useFlexGap
            spacing={1}
            sx={{ flexWrap: 'wrap' }}
          >
            <Label color={STATUS_COLOR[block.status]}>{t(`season_status_${block.status}`)}</Label>
            <Label color={BLOCK_COLOR[block.type]}>{t(`season_mesocycle_${block.type}`)}</Label>
            {block.version > 1 && (
              <Label variant="outlined">
                {t('training_week_version', { count: block.version })}
              </Label>
            )}
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {rangeText(block)}
            </Typography>
            <Box sx={{ flexGrow: 1 }} />
            {canEdit && <SaveState state={state} />}
          </Stack>
          <SaveProblem state={state} onRetry={flush} onReload={handleReload} />

          {text('objective', 'season_mesocycle_objective')}

          {objectives.length > 0 && (
            <Stack spacing={1}>
              <Typography variant="subtitle2">{t('season_inherited')}</Typography>
              <Stack direction="row" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
                {objectives
                  .filter((item) => canEdit || form.objectiveIds.includes(item.id))
                  .map((item) => {
                    const chosen = form.objectiveIds.includes(item.id);
                    return (
                      <Chip
                        key={item.id}
                        label={item.text}
                        color={chosen ? 'primary' : 'default'}
                        variant={chosen ? 'filled' : 'outlined'}
                        icon={chosen ? <Iconify icon="eva:checkmark-fill" /> : undefined}
                        aria-pressed={chosen}
                        onClick={canEdit ? () => toggleObjective(item.id) : undefined}
                        sx={{
                          height: 'auto',
                          py: 0.5,
                          '& .MuiChip-label': { whiteSpace: 'normal' },
                        }}
                      />
                    );
                  })}
              </Stack>
            </Stack>
          )}

          {text('principles', 'season_priority_principles', 'season_priority_principles_hint')}

          <Stack spacing={1}>
            <Stack direction="row" spacing={1} alignItems="center">
              <Typography variant="subtitle2">{t('season_content')}</Typography>
              {total > 0 && (
                <Label color={total === 100 ? 'success' : 'warning'}>{`${total} %`}</Label>
              )}
            </Stack>
            <Box
              sx={{
                columnGap: 4,
                rowGap: 1,
                display: 'grid',
                gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)' },
              }}
            >
              {CONTENTS.map((name) => (
                <Stack key={name} direction="row" spacing={2} alignItems="center">
                  <Typography variant="body2" sx={{ width: 110, flexShrink: 0 }}>
                    {t(`season_content_${name}`)}
                  </Typography>
                  <Slider
                    step={5}
                    size="small"
                    disabled={!canEdit}
                    aria-label={t(`season_content_${name}`)}
                    value={form.content[name]}
                    onChange={(_, value) => change({ content: { ...form.content, [name]: value } })}
                  />
                  <Typography variant="body2" sx={{ width: 44, flexShrink: 0, textAlign: 'right' }}>
                    {`${form.content[name]} %`}
                  </Typography>
                </Stack>
              ))}
            </Box>
          </Stack>

          <Stack spacing={1}>
            <Stack direction="row" spacing={2} alignItems="center">
              <Typography variant="subtitle2">{t('season_mesocycle_weeks')}</Typography>
              {canEdit && !simple && !form.loads.some(Boolean) && (
                <Button
                  size="small"
                  variant="soft"
                  onClick={() => change({ loads: suggestLoads(block.type, weeks.length) })}
                >
                  {t('season_suggest_loads')}
                </Button>
              )}
            </Stack>
            {weeks.map((week, index) => {
              const played = matches.filter(
                (match) => match.date >= week.startDate && match.date <= week.endDate
              );
              const planned = allWeeks.find(
                (item) =>
                  item.createdBy === plan.createdBy &&
                  item.startDate <= week.endDate &&
                  item.endDate >= week.startDate
              );
              const isNow =
                localDay(Date.now()) >= week.startDate && localDay(Date.now()) <= week.endDate;
              return (
                <Box
                  key={week.monday}
                  sx={{
                    p: 1.5,
                    gap: 1.5,
                    display: 'grid',
                    borderRadius: 1.5,
                    alignItems: 'center',
                    bgcolor: (theme) => theme.palette.background.neutral,
                    ...(isNow && { outline: (theme) => `solid 2px ${theme.palette.primary.main}` }),
                    gridTemplateColumns: { xs: '1fr 130px', sm: '1.4fr 1fr 190px 130px' },
                  }}
                >
                  <div>
                    <Typography variant="subtitle2">
                      {t('season_week_number', { count: index + 1 })}
                    </Typography>
                    <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                      {rangeText(week)}
                    </Typography>
                  </div>
                  <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                    {played.length > 1 && t('season_match_count', { count: played.length })}
                    {played.length === 1 && played[0].title}
                    {!played.length && t('season_no_match')}
                  </Typography>
                  {simple ? (
                    <span />
                  ) : (
                    <TextField
                      select
                      size="small"
                      disabled={!canEdit}
                      label={t('season_week_load')}
                      value={form.loads[index] || ''}
                      onChange={(event) => setLoad(index, event.target.value || null)}
                      InputLabelProps={{ shrink: true }}
                      SelectProps={{ displayEmpty: true }}
                    >
                      <MenuItem value="">{t('training_week_none')}</MenuItem>
                      {LOADS.map((load) => (
                        <MenuItem key={load} value={load}>
                          {t(`training_load_${load}`)}
                        </MenuItem>
                      ))}
                    </TextField>
                  )}
                  {(planned || isAuthor) && (
                    <Button
                      size="small"
                      variant="soft"
                      color={planned ? 'inherit' : 'primary'}
                      component={RouterLink}
                      href={weekHref(week.monday, planned?.id)}
                      state={stateFor(routes.week)}
                    >
                      {planned
                        ? t(`training_week_status_${planned.status}`)
                        : t('season_plan_week')}
                    </Button>
                  )}
                  <WeekTrainings week={week} workspaceId={workspaceId} sx={{ gridColumn: '1 / -1' }} />
                </Box>
              );
            })}
          </Stack>

          <SeasonActions
            plan={plan}
            mesocycle={block}
            checks={checkMesocycle({ ...form, ...(simple && { loads: ['low'] }) })}
            workspaceId={workspaceId}
            role={role}
            userId={userId}
            settings={settings}
            beforeSubmit={flush}
          />
        </Stack>
      </Card>

      {(block.evaluation || (isAuthor && block.startDate <= localDay(Date.now()))) && (
        <Evaluation
          plan={plan}
          block={block}
          canWrite={isAuthor}
          workspaceId={workspaceId}
          beforeSave={flush}
        />
      )}
      <SeasonHistory plan={plan} mesocycle={block} workspaceId={workspaceId} />
    </Stack>
  );
}

// How it went. It is written at the end and needs no new review.
function Evaluation({ plan, block, canWrite, workspaceId, beforeSave }) {
  const { t } = useTranslation();
  const [text, setText] = useState(block.evaluation);
  const [saving, setSaving] = useState(false);

  const handleSave = async () => {
    setSaving(true);
    try {
      const updatedAt = await beforeSave();
      if (!updatedAt) throw new Error('The mesocycle could not be saved');
      await evaluateMesocycle(plan.id, block.id, { evaluation: text, updatedAt }, workspaceId);
      toast.success(t('season_evaluation_saved'));
    } catch (error) {
      console.error(error);
      toast.error(
        t(error?.status === 409 ? 'season_changed_meanwhile' : 'training_week_action_error')
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card sx={{ p: { xs: 2, md: 3 } }}>
      <Stack spacing={2} alignItems="flex-start">
        <Typography variant="h6">{t('season_evaluation_title')}</Typography>
        <TextField
          fullWidth
          multiline
          minRows={3}
          disabled={!canWrite}
          label={t('season_evaluation_label')}
          value={text}
          onChange={(event) => setText(event.target.value)}
          inputProps={{ maxLength: 2000 }}
        />
        {canWrite && (
          <LoadingButton
            variant="soft"
            loading={saving}
            disabled={text === block.evaluation}
            onClick={handleSave}
          >
            {t('season_evaluation_save')}
          </LoadingButton>
        )}
      </Stack>
    </Card>
  );
}
