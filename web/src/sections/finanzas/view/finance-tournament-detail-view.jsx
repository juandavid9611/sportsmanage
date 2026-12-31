import { useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

import Button from '@mui/material/Button';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetFinanceTournament } from 'src/actions/finance-tournaments';

import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { useSettingsContext } from 'src/components/settings';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { FinanceTournamentPanel } from '../finance-tournament-panel';
import { financeTournamentsErrorMessage } from '../finance-tournament-logic';

// ----------------------------------------------------------------------
// Detalle de un torneo de Finanzas: presupuesto (datos + costos), esperado vs real, cobros y
// egresos del torneo. No depende de la categoría activa.

export function FinanceTournamentDetailView() {
  const { t } = useTranslation();
  const { id } = useParams();
  const settings = useSettingsContext();
  const { tournament, tournamentLoading, tournamentError } = useGetFinanceTournament(id);

  const name = tournament?.name || '';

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
        sx={{ mb: 3 }}
      />

      {tournamentError ? (
        <EmptyContent
          filled
          title={
            tournamentError.status === 404
              ? t('label_finance_tournament_not_found')
              : financeTournamentsErrorMessage(tournamentError, t)
          }
          description={
            tournamentError.status === 404
              ? t('label_finance_tournament_not_found_hint')
              : undefined
          }
          action={
            <Button
              variant="soft"
              component={RouterLink}
              href={paths.dashboard.finanzas.tournaments}
              startIcon={<Iconify icon="eva:arrow-ios-back-fill" />}
              sx={{ mt: 2 }}
            >
              {t('label_finance_tournament_back_to_list')}
            </Button>
          }
          sx={{ py: 10 }}
        />
      ) : tournamentLoading || !tournament ? (
        <LoadingScreen />
      ) : (
        <FinanceTournamentPanel key={id} tournament={tournament} />
      )}
    </DashboardContent>
  );
}
