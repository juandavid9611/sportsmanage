import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Grid from '@mui/material/Unstable_Grid2';
import Typography from '@mui/material/Typography';
import LinearProgress from '@mui/material/LinearProgress';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { fCurrency } from 'src/utils/format-number';

import { DashboardContent } from 'src/layouts/dashboard';
import {
  useGetTournamentBudgets,
  useGetTournamentBudgetSummary,
} from 'src/actions/tournament-budget';

import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { useSettingsContext } from 'src/components/settings';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useClubFinance } from '../use-club-finance';
import { percentOf } from '../tournament-budget-logic';

// ----------------------------------------------------------------------
// Torneos del club en Finanzas: uno por tarjeta con lo esperado y lo recaudado. La lista
// (GET /club-tournament-budgets) trae nombre, precio y líneas; los jugadores y lo recaudado salen
// del resumen de cada torneo (se pide en cada tarjeta).

export function TournamentBudgetListView() {
  const { t } = useTranslation();
  const settings = useSettingsContext();
  const { tournamentBudgets, tournamentBudgetsLoading, tournamentBudgetsError } =
    useGetTournamentBudgets();

  const withoutBudget = tournamentBudgets.filter((row) => !row.configured).length;

  return (
    <DashboardContent maxWidth={settings.themeStretch ? false : 'lg'}>
      <CustomBreadcrumbs
        heading={t('label_finanzas_tournaments')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('label_finanzas'), href: paths.dashboard.finanzas.root },
          { name: t('label_finanzas_tournaments') },
        ]}
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      {tournamentBudgetsError ? (
        <EmptyContent filled title="No se pudieron cargar los torneos" sx={{ py: 10 }} />
      ) : tournamentBudgetsLoading ? (
        <LoadingScreen />
      ) : tournamentBudgets.length === 0 ? (
        <EmptyContent
          filled
          title="Todavía no hay torneos"
          description="Los torneos se crean en Torneos del Club. Cuando existan, aquí armas su presupuesto: precio por jugador, costos y cobros a la plantilla."
          action={
            <Button
              variant="contained"
              component={RouterLink}
              href={paths.dashboard.clubTournaments}
              startIcon={<Iconify icon="solar:medal-star-bold" />}
              sx={{ mt: 3 }}
            >
              Ir a Torneos del Club
            </Button>
          }
          sx={{ py: 10 }}
        />
      ) : (
        <Stack spacing={3}>
          {withoutBudget > 0 && (
            <Alert severity="info">
              {withoutBudget === 1
                ? '1 torneo todavía no tiene presupuesto.'
                : `${withoutBudget} torneos todavía no tienen presupuesto.`}{' '}
              Ábrelo para definir el precio por jugador y los costos.
            </Alert>
          )}

          <Grid container spacing={{ xs: 2, md: 3 }}>
            {tournamentBudgets.map((row) => (
              <Grid key={row.tournament_id} xs={12} md={6}>
                <TournamentBudgetCard row={row} />
              </Grid>
            ))}
          </Grid>
        </Stack>
      )}
    </DashboardContent>
  );
}

// ----------------------------------------------------------------------

function TournamentBudgetCard({ row }) {
  const { categoryNameOf } = useClubFinance();
  const { summary } = useGetTournamentBudgetSummary(row.tournament_id);

  const configured = !!row.configured;
  const expected = summary?.expected;
  const real = summary?.real;
  const players = summary?.players;
  const profit = Number(expected?.profit) || 0;
  const income = Number(expected?.income) || 0;
  const subtitle = [categoryNameOf(row.workspace_id), row.category].filter(Boolean).join(' · ');

  return (
    <Card
      component={RouterLink}
      href={paths.dashboard.finanzas.tournament(row.tournament_id)}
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
            {row.tournament_name}
          </Typography>
          {subtitle && (
            <Typography variant="caption" sx={{ color: 'text.secondary' }} noWrap>
              {subtitle}
            </Typography>
          )}
        </Box>
        {configured ? (
          <Chip
            size="small"
            variant="soft"
            label={`${fCurrency(row.price_per_player) || '$0'} por jugador`}
          />
        ) : (
          <Chip size="small" variant="soft" color="warning" label="Sin presupuesto" />
        )}
      </Stack>

      {!configured ? (
        <Stack
          direction="row"
          alignItems="center"
          spacing={0.5}
          sx={{ mt: 3, color: 'primary.main', typography: 'subtitle2' }}
        >
          Armar presupuesto
          <Iconify icon="eva:arrow-ios-forward-fill" width={18} />
        </Stack>
      ) : !summary ? (
        <Box sx={{ py: 3 }}>
          <LinearProgress />
        </Box>
      ) : (
        <Stack spacing={2} sx={{ mt: 2.5 }}>
          <Box
            sx={{
              display: 'grid',
              gap: 2,
              gridTemplateColumns: { xs: 'repeat(2, 1fr)', sm: 'repeat(4, 1fr)' },
            }}
          >
            <Metric label="Jugadores" value={String(players ?? 0)} />
            <Metric label="Ingreso esperado" value={fCurrency(income) || '$0'} />
            <Metric label="Costos" value={fCurrency(expected.costs) || '$0'} />
            <Metric
              label="Utilidad esperada"
              value={fCurrency(profit) || '$0'}
              color={profit === 0 ? 'text.primary' : profit < 0 ? 'error.main' : 'success.main'}
            />
          </Box>

          <Box>
            <Stack direction="row" justifyContent="space-between" spacing={2}>
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                Recaudado
              </Typography>
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                {fCurrency(real?.collected) || '$0'} de {fCurrency(income) || '$0'}
              </Typography>
            </Stack>
            <LinearProgress
              variant="determinate"
              color="success"
              value={percentOf(real?.collected, income)}
              sx={{ height: 8, borderRadius: 1, mt: 0.5 }}
            />
          </Box>
        </Stack>
      )}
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
