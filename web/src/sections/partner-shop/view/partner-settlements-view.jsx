import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetPartnerSettlements } from 'src/actions/partner-shop';

import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { SettlementList } from '../settlement-list';

// ----------------------------------------------------------------------

// Lo que cada aliado le debe al club por mes, según los pedidos entregados.
export function PartnerSettlementsView() {
  const { settlements, settlementsLoading, settlementsError } = useGetPartnerSettlements();

  const content = () => {
    if (settlementsLoading) return <LoadingScreen />;
    if (settlementsError)
      return (
        <EmptyContent
          filled
          title="No se pudieron cargar las cuentas"
          description={settlementsError.message}
        />
      );
    if (!settlements.length)
      return (
        <EmptyContent
          filled
          title="Aún no hay cuentas"
          description="Cuando un aliado entregue un pedido, verás aquí la ganancia del club."
          sx={{ py: 8 }}
        />
      );
    return <SettlementList settlements={settlements} />;
  };

  return (
    <DashboardContent maxWidth="md">
      <CustomBreadcrumbs
        heading="Cuentas con aliados"
        links={[{ name: 'Aliados', href: paths.dashboard.partners.root }, { name: 'Cuentas' }]}
        sx={{ mb: { xs: 2, md: 3 } }}
      />
      <Typography variant="body2" sx={{ color: 'text.secondary', mb: 3 }}>
        El aliado le cobra al jugador y le entrega al club su ganancia. Solo cuentan los pedidos
        entregados, en el mes de la entrega.
      </Typography>
      {content()}
    </DashboardContent>
  );
}
