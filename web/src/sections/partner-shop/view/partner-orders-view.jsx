import { paths } from 'src/routes/paths';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetPartnerOrders } from 'src/actions/partner-shop';

import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { PartnerOrderList } from '../partner-order-list';
import { PartnerOrderStatusActions } from '../partner-order-status-actions';

// ----------------------------------------------------------------------

export function PartnerOrdersView() {
  const { orders, ordersLoading, ordersError } = useGetPartnerOrders();

  const content = () => {
    if (ordersLoading) return <LoadingScreen />;
    if (ordersError)
      return (
        <EmptyContent
          filled
          title="No se pudieron cargar los pedidos"
          description={ordersError.message}
        />
      );
    return (
      <PartnerOrderList
        orders={orders}
        showBuyer
        renderActions={(order) => <PartnerOrderStatusActions order={order} />}
        emptyTitle="Aún no tienes pedidos"
        emptyText="Cuando un jugador del club te pida algo, aparecerá aquí con sus datos de contacto."
      />
    );
  };

  return (
    <DashboardContent maxWidth="md">
      <CustomBreadcrumbs
        heading="Pedidos"
        links={[{ name: 'Inicio', href: paths.partnerPortal.root }, { name: 'Pedidos' }]}
        sx={{ mb: { xs: 2, md: 3 } }}
      />
      {content()}
    </DashboardContent>
  );
}
