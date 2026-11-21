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
import { FinanceTournamentNewDialog } from '../finance-tournament-new-dialog';
import {
  percentOf,
  profitColor,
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
        sx={{ mb: { xs: 3, md: 5 } }}
      />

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
  const totals = row.totals || {};
  const status = tournamentStatusOption(row.status);
  const income = Number(totals.expected_income) || 0;
  const profit = Number(totals.expected_profit) || 0;
  const subtitle = [
    categoryNameOf(row.workspace_id),
    row.start_date && `${fDate(row.start_date)}${row.end_date ? ` – ${fDate(row.end_date)}` : ''}`,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <Card
      component={RouterLink}
      href={paths.dashboard.finanzas.tournament(row.id)}
      sx={{
        p: 2.5,
        height: 1,
        display: 'block',
        color: 'inherit',
        textDecoration: 'none',
        boxShadow: 'none',
        border: (theme) => `1px solid ${theme.palette.divider}`,
        transition: (theme) => theme.transitions.create(['border-color', 'box-shadow']),
        '&:hover': { boxShadow: (theme) => theme.customShadows?.z8 },
      }}
    >
      <Stack direction="row" alignItems="flex-start" justifyContent="space-between" spacing={1}>
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="subtitle1" noWrap>
            {row.name}
          </Typography>
          <Typography variant="caption" sx={{ color: 'text.secondary' }} noWrap>
            {subtitle ||
              t('label_finance_tournament_price_per_player_short', { price: fCurrency(row.price_per_player) || '$0' })}
          </Typography>
        </Box>
        <Chip size="small" variant="soft" color={status.color} label={t(status.labelKey)} />
      </Stack>

      <Stack spacing={2} sx={{ mt: 2.5 }}>
        <Box
          sx={{
            display: 'grid',
            gap: 2,
            gridTemplateColumns: { xs: 'repeat(2, 1fr)', sm: 'repeat(4, 1fr)' },
          }}
        >
          <Metric label={t('label_finance_tournament_expected_players')} value={String(row.expected_players ?? 0)} />
          <Metric label={t('label_finance_tournament_expected_income')} value={fCurrency(income) || '$0'} />
          <Metric label={t('label_finance_tournament_costs')} value={fCurrency(totals.costs) || '$0'} />
          <Metric
            label={t('label_finance_tournament_expected_profit')}
            value={fCurrency(profit) || '$0'}
            color={profitColor(profit)}
          />
        </Box>

        <Box>
          <Stack direction="row" justifyContent="space-between" spacing={2}>
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              {t('label_finance_tournament_collected')}
            </Typography>
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              {t('label_finance_tournament_collected_of', {
                collected: fCurrency(totals.collected) || '$0',
                total: fCurrency(income) || '$0',
              })}
            </Typography>
          </Stack>
          <LinearProgress
            variant="determinate"
            color="success"
            value={percentOf(totals.collected, income)}
            sx={{ height: 8, borderRadius: 1, mt: 0.5 }}
          />
          {Number(totals.spent) > 0 && (
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              {t('label_finance_tournament_spent_amount', { amount: fCurrency(totals.spent) })}
              {' · '}
              {t('label_finance_tournament_real_profit_lower')}{' '}
              <Box component="span" sx={{ color: profitColor(totals.real_profit) }}>
                {fCurrency(totals.real_profit) || '$0'}
              </Box>
            </Typography>
          )}
        </Box>
      </Stack>
    </Card>
  );
}

function Metric({ label, value, color = 'text.primary' }) {
  return (
    <Box sx={{ minWidth: 0 }}>
      <Typography variant="caption" sx={{ color: 'text.secondary', display: 'block' }} noWrap>
        {label}
      </Typography>
      <Typography variant="subtitle2" sx={{ color }} noWrap>
        {value}
      </Typography>
    </Box>
  );
}
