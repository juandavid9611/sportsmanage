import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Tooltip from '@mui/material/Tooltip';
import Grid from '@mui/material/Unstable_Grid2';
import Typography from '@mui/material/Typography';
import LinearProgress from '@mui/material/LinearProgress';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { fDate } from 'src/utils/format-time';
import { fCurrency } from 'src/utils/format-number';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetFinanceTournaments } from 'src/actions/finance-tournaments';

import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { useSettingsContext } from 'src/components/settings';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useClubFinance } from '../use-club-finance';
import { BudgetSplitBar } from '../budget-summary-card';
import { planTotals, TOURNAMENT_BLOCKS } from '../budget-logic';
import { FinanceTournamentNewDialog } from '../finance-tournament-new-dialog';
import {
  percentOf,
  profitColor,
  draftToBudget,
  tournamentToDraft,
  tournamentStatusOption,
  financeTournamentsErrorMessage,
} from '../finance-tournament-logic';

// ----------------------------------------------------------------------
// Finanzas > Torneos: los torneos que el club presupuesta (registro propio de Finanzas, no los de
// Torneos del Club). Una tarjeta por torneo con lo esperado y lo recaudado; la API trae los
// totales de todos en una sola llamada (GET /finance-tournaments).

export function FinanceTournamentListView() {
  const { t } = useTranslation();
  const settings = useSettingsContext();
  const { financeTournaments, financeTournamentsLoading, financeTournamentsError } =
    useGetFinanceTournaments();
  const [newOpen, setNewOpen] = useState(false);

  const notDeployed = financeTournamentsError?.status === 503;
  // Sin la tabla (503) crear también fallaría: el botón se desactiva y dice por qué.
  const newButton = (
    <Tooltip
      title={
        financeTournamentsError
          ? notDeployed
            ? t('label_finance_tournament_new_disabled_not_deployed')
            : t('label_finance_tournament_new_disabled_loading')
          : ''
      }
    >
      <span>
        <Button
          variant="contained"
          startIcon={<Iconify icon="mingcute:add-line" />}
          onClick={() => setNewOpen(true)}
          disabled={!!financeTournamentsError}
        >
          {t('label_finance_tournament_new')}
        </Button>
      </span>
    </Tooltip>
  );

  return (
    <DashboardContent maxWidth={settings.themeStretch ? false : 'lg'}>
      <CustomBreadcrumbs
        heading={t('label_finanzas_tournaments')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('label_finanzas'), href: paths.dashboard.finanzas.root },
          { name: t('label_finanzas_tournaments') },
        ]}
        action={newButton}
        sx={{ mb: 1 }}
      />
      <Typography variant="body2" sx={{ mb: 3, color: 'text.secondary' }}>
        {t('label_finance_tournament_page_hint')}
      </Typography>

      {financeTournamentsError ? (
        <EmptyContent
          filled
          title={
            notDeployed
              ? t('label_finance_tournament_unavailable_title')
              : t('label_finance_tournament_err_load')
          }
          description={financeTournamentsErrorMessage(financeTournamentsError, t)}
          sx={{ py: 10 }}
        />
      ) : financeTournamentsLoading ? (
        <LoadingScreen />
      ) : financeTournaments.length === 0 ? (
        <EmptyContent
          filled
          title={t('label_finance_tournament_empty_title')}
          description={t('label_finance_tournament_empty_description')}
          action={
            <Box sx={{ mt: 3 }}>
              <Button
                variant="contained"
                startIcon={<Iconify icon="mingcute:add-line" />}
                onClick={() => setNewOpen(true)}
              >
                {t('label_finance_tournament_new')}
              </Button>
            </Box>
          }
          sx={{ py: 10 }}
        />
      ) : (
        <Grid container spacing={{ xs: 2, md: 3 }}>
          {financeTournaments.map((row) => (
            <Grid key={row.id} xs={12} md={6}>
              <FinanceTournamentCard row={row} />
            </Grid>
          ))}
        </Grid>
      )}

      {newOpen && <FinanceTournamentNewDialog open onClose={() => setNewOpen(false)} />}
    </DashboardContent>
  );
}

// ----------------------------------------------------------------------

function FinanceTournamentCard({ row }) {
  const { t } = useTranslation();
  const { categoryNameOf } = useClubFinance();
  const status = tournamentStatusOption(row.status);
  const real = row.totals || {};
  const { items, plan } = draftToBudget(tournamentToDraft(row), '');
  const totals = planTotals(items, plan);
  const left = totals.income - totals.expense;
  const subtitle = [
    categoryNameOf(row.workspace_id),
    row.start_date && `${fDate(row.start_date)}${row.end_date ? ` – ${fDate(row.end_date)}` : ''}`,
    row.expected_players > 0 &&
      t('label_finance_tournament_n_players_plain', { count: row.expected_players }),
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <Card
      component={RouterLink}
      href={paths.dashboard.finanzas.tournament(row.id)}
      sx={{
        p: 3,
        height: 1,
        display: 'block',
        color: 'inherit',
        textDecoration: 'none',
        transition: (theme) => theme.transitions.create('box-shadow'),
        '&:hover': { boxShadow: (theme) => theme.customShadows?.z20 },
      }}
    >
      <Stack direction="row" alignItems="flex-start" justifyContent="space-between" spacing={1}>
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="h6" noWrap>
            {row.name}
          </Typography>
          <Typography variant="body2" sx={{ color: 'text.secondary' }} noWrap>
            {subtitle}
          </Typography>
        </Box>
        <Chip size="small" variant="soft" color={status.color} label={t(status.labelKey)} />
      </Stack>

      <Stack direction="row" alignItems="baseline" spacing={1} sx={{ mt: 2.5, mb: 1.5 }}>
        <Typography variant="h4" sx={{ color: profitColor(left) }}>
          {fCurrency(Math.abs(left))}
        </Typography>
        <Typography variant="body2" sx={{ color: 'text.secondary' }}>
          {t(left < 0 ? 'label_finance_tournament_short' : 'label_finance_tournament_left')}
        </Typography>
      </Stack>
      <BudgetSplitBar totals={totals} blocks={TOURNAMENT_BLOCKS} height={8} />

      <Box sx={{ mt: 2.5, gap: 2, display: 'grid', gridTemplateColumns: '1fr 1fr' }}>
        <Progress
          color="success"
          label={t('label_budget_received')}
          actual={real.collected}
          planned={totals.income}
        />
        <Progress
          color={Number(real.spent) > totals.expense ? 'error' : 'primary'}
          label={t('label_budget_spent')}
          actual={real.spent}
          planned={totals.expense}
        />
      </Box>
    </Card>
  );
}

function Progress({ label, color, actual, planned }) {
  const { t } = useTranslation();
  return (
    <Box sx={{ minWidth: 0 }}>
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {label}
      </Typography>
      <Typography variant="subtitle2">{fCurrency(actual || 0)}</Typography>
      <LinearProgress
        variant="determinate"
        color={color}
        value={percentOf(actual, planned)}
        sx={{ my: 0.75, height: 6, borderRadius: 1 }}
      />
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {t('label_budget_of', { amount: fCurrency(planned) })}
      </Typography>
    </Box>
  );
}
