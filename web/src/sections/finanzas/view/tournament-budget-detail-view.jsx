import { useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

import Button from '@mui/material/Button';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetTournamentBudget } from 'src/actions/tournament-budget';

import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { useSettingsContext } from 'src/components/settings';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { TournamentBudgetPanel } from '../tournament-budget-panel';

// ----------------------------------------------------------------------
// Detalle del presupuesto de un torneo del club, en Finanzas. Es el mismo panel que antes vivía en
// la pestaña del torneo; la plantilla es de solo lectura (se edita en Torneos del Club) y sus
// números salen del resumen de la API, así que no depende de la categoría activa.

export function TournamentBudgetDetailView() {
  const { t } = useTranslation();
  const { id } = useParams();
  const settings = useSettingsContext();
  const { budget, budgetLoading, budgetError } = useGetTournamentBudget(id);

  const name = budget?.tournament_name || '';

  return (
    <DashboardContent maxWidth={settings.themeStretch ? false : 'lg'}>
      <CustomBreadcrumbs
        heading={name || t('label_finanzas_tournaments')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('label_finanzas'), href: paths.dashboard.finanzas.root },
          { name: t('label_finanzas_tournaments'), href: paths.dashboard.finanzas.tournaments },
          { name: name || '...' },
        ]}
        sx={{ mb: { xs: 3, md: 5 } }}
      />

      {budgetError ? (
        <EmptyContent
          filled
          title="No se encontró el torneo"
          description="Puede que se haya eliminado en Torneos del Club."
          action={
            <Button
              variant="soft"
              component={RouterLink}
              href={paths.dashboard.finanzas.tournaments}
              startIcon={<Iconify icon="eva:arrow-ios-back-fill" />}
              sx={{ mt: 2 }}
            >
              Volver a Torneos
            </Button>
          }
          sx={{ py: 10 }}
        />
      ) : budgetLoading || !budget ? (
        <LoadingScreen />
      ) : (
        <TournamentBudgetPanel key={id} tournament={{ id, name }} />
      )}
    </DashboardContent>
  );
}
