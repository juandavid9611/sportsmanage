import { mutate } from 'swr';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, useSearchParams } from 'react-router-dom';

import Card from '@mui/material/Card';
import Step from '@mui/material/Step';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Stepper from '@mui/material/Stepper';
import StepButton from '@mui/material/StepButton';
import LoadingButton from '@mui/lab/LoadingButton';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';
import { RouterLink } from 'src/routes/components';

import { checkSeason } from 'src/utils/training-season';
import { addDays, localDay } from 'src/utils/training-week';
import { getWeekAccess, isTrainingStaff } from 'src/utils/training-session-access';

import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetTrainingSettings } from 'src/actions/training-sessions';
import {
  useGetSeason,
  createSeason,
  updateSeason,
  useGetSeasonMatches,
} from 'src/actions/season-plans';

import { toast } from 'src/components/snackbar';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useAuthContext } from 'src/auth/hooks';

import { useAutosave } from '../plan/use-autosave';
import { SeasonModel } from '../season/season-model';
import { seasonForm } from '../season/season-options';
import { SeasonChecks } from '../season/season-checks';
import { SeasonBlocks } from '../season/season-blocks';
import { SeasonBasics } from '../season/season-basics';
import { SeasonActions } from '../season/season-actions';
import { SeasonSummary } from '../season/season-summary';
import { SeasonTimeline } from '../season/season-timeline';
import { SaveState, SaveProblem } from '../plan/save-state';

// ----------------------------------------------------------------------

const routes = paths.dashboard.trainingSessions;
const STEPS = ['basics', 'model', 'blocks', 'submit'];

function Page({ title, plan, children }) {
  const { t } = useTranslation();
  return (
    <DashboardContent maxWidth="lg">
      <CustomBreadcrumbs
        heading={title}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('season_title'), href: routes.season },
          ...(plan ? [{ name: plan.name, href: routes.seasonDetails(plan.id) }] : []),
          { name: plan ? t('season_edit') : title },
        ]}
        sx={{ mb: 3 }}
      />
      {children}
    </DashboardContent>
  );
}

function Steps({ step, onStep }) {
  const { t } = useTranslation();
  return (
    <Stepper nonLinear alternativeLabel activeStep={step} sx={{ mb: 3 }}>
      {STEPS.map((name, index) => (
        <Step key={name} disabled={!onStep && index > 0}>
          <StepButton onClick={() => onStep?.(index)}>{t(`season_tab_${name}`)}</StepButton>
        </Step>
      ))}
    </Stepper>
  );
}

// ----------------------------------------------------------------------

export function SeasonCreateView() {
  const { t } = useTranslation();
  const router = useRouter();
  const { selectedWorkspace, workspaceRole } = useWorkspace();
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState(() => {
    const today = localDay(Date.now());
    return {
      name: '',
      startDate: today,
      endDate: addDays(today, 7 * 24 - 1),
      stage: null,
      trainingDays: [],
      periods: [],
      mesocycles: [],
    };
  });

  if (!selectedWorkspace || !workspaceRole) return <LoadingScreen />;
  if (!isTrainingStaff(workspaceRole)) return <Navigate to={routes.list} replace />;

  const handleCreate = async () => {
    setSaving(true);
    try {
      const plan = await createSeason(form, selectedWorkspace.id);
      router.push(`${routes.editSeason(plan.id)}?step=2`);
    } catch (error) {
      console.error(error);
      toast.error(
        t(error?.status === 409 ? 'season_already_exists' : 'training_week_action_error')
      );
      setSaving(false);
    }
  };

  return (
    <Page title={t('season_new')}>
      <Steps step={0} />
      <Card sx={{ p: { xs: 2, md: 3 } }}>
        <SeasonBasics
          form={form}
          onChange={(changes) => setForm((prev) => ({ ...prev, ...changes }))}
        />
      </Card>
      <Stack direction="row" justifyContent="flex-end" sx={{ mt: 3 }}>
        <LoadingButton
          variant="contained"
          loading={saving}
          disabled={!form.name.trim()}
          onClick={handleCreate}
        >
          {t('season_create')}
        </LoadingButton>
      </Stack>
    </Page>
  );
}

// ----------------------------------------------------------------------

export function SeasonEditView({ id }) {
  const { t } = useTranslation();
  const { user } = useAuthContext();
  const { selectedWorkspace, workspaceRole } = useWorkspace();
  const { plan, planLoading, planError } = useGetSeason(selectedWorkspace?.id, id);

  if (!selectedWorkspace || !workspaceRole || planLoading) return <LoadingScreen />;
  if (planError || !plan)
    return (
      <Page title={t('season_edit')}>
        <Alert severity="error">{t('season_not_found')}</Alert>
      </Page>
    );
  // Submitted or approved, or of somebody else: it is only read.
  if (!getWeekAccess(plan, { role: workspaceRole, userId: user?.id }).canEdit)
    return <Navigate to={routes.seasonDetails(id)} replace />;
  return (
    <Editor
      key={plan.id}
      plan={plan}
      role={workspaceRole}
      userId={user?.id}
      workspaceId={selectedWorkspace.id}
    />
  );
}

function Editor({ plan, role, userId, workspaceId }) {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const step = Math.min(STEPS.length, Math.max(1, Number(params.get('step')) || 1)) - 1;
  const goTo = (index) => {
    setParams({ step: index + 1 }, { replace: true });
    window.scrollTo(0, 0);
  };

  const { settings } = useGetTrainingSettings({ id: workspaceId }, true);
  const { form, state, change, flush, reset } = useAutosave({
    source: plan,
    formOf: seasonForm,
    // A blank name is not stored: the last one stays until there is a new one.
    save: (next, updatedAt) =>
      updateSeason(
        plan.id,
        { ...next, name: next.name.trim() || plan.name, updatedAt },
        workspaceId
      ),
  });
  const { matches, matchesLoading } = useGetSeasonMatches(
    workspaceId,
    form.startDate,
    form.endDate
  );

  const handleReload = () =>
    mutate((key) => typeof key === 'string' && key.includes(`${plan.id}?`)).then((all) =>
      reset(all.find((item) => item?.id === plan.id) || plan)
    );

  // With what is on the screen, also what is still being saved.
  const current = { ...plan, ...form };

  return (
    <Page title={form.name || t('season_edit')} plan={plan}>
      <Steps step={step} onStep={goTo} />

      <Card sx={{ p: { xs: 2, md: 3 } }}>
        <Stack spacing={3}>
          <Stack direction="row" justifyContent="flex-end">
            <SaveState state={state} />
          </Stack>
          <SaveProblem state={state} onRetry={flush} onReload={handleReload} />
          {plan.status === 'rejected' && step < 3 && (
            <Alert severity="warning">{plan.reviewComment}</Alert>
          )}

          {step === 0 && <SeasonBasics form={form} onChange={change} />}
          {step === 1 && <SeasonModel form={form} onChange={change} />}
          {step === 2 && (
            <SeasonBlocks
              form={form}
              matches={matches}
              matchesLoading={matchesLoading}
              onChange={change}
            />
          )}
          {step === 3 && (
            <>
              <SeasonChecks checks={checkSeason(current)} />
              <SeasonTimeline
                plan={current}
                matches={matches}
                showLoads={form.stage !== 'initiation'}
              />
              <SeasonSummary plan={current} />
              <SeasonActions
                plan={plan}
                checks={checkSeason(current)}
                workspaceId={workspaceId}
                role={role}
                userId={userId}
                settings={settings}
                beforeSubmit={flush}
              />
            </>
          )}
        </Stack>
      </Card>

      <Stack direction="row" justifyContent="space-between" sx={{ mt: 3 }}>
        <Button
          variant="soft"
          color="inherit"
          {...(step > 0
            ? { onClick: () => goTo(step - 1) }
            : { component: RouterLink, href: routes.seasonDetails(plan.id) })}
        >
          {t('label_back')}
        </Button>
        {step < 3 ? (
          <Button variant="contained" onClick={() => goTo(step + 1)}>
            {t('label_next')}
          </Button>
        ) : (
          <Button variant="soft" component={RouterLink} href={routes.seasonDetails(plan.id)}>
            {t('season_later')}
          </Button>
        )}
      </Stack>
    </Page>
  );
}
