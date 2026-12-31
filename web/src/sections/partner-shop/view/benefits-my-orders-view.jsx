import Button from '@mui/material/Button';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetMyBenefitOrders } from 'src/actions/partner-shop';

import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { PartnerOrderList } from '../partner-order-list';

// ----------------------------------------------------------------------

export function BenefitsMyOrdersView() {
  const { orders, ordersLoading, ordersError } = useGetMyBenefitOrders();

  const content = () => {
    if (ordersLoading) return <LoadingScreen />;
    if (ordersError)
      return (
        <EmptyContent
          filled
          title="No se pudieron cargar tus pedidos"
          description={ordersError.message}
        />
      );
    return (
      <PartnerOrderList
        orders={orders}
        showPartner
        emptyTitle="Aún no has hecho pedidos"
        emptyText="Los productos de las empresas aliadas del club están en la Tienda."
      />
    );
  };

  return (
    <DashboardContent maxWidth="md">
      <CustomBreadcrumbs
        heading="Mis pedidos a aliados"
        links={[{ name: 'Tienda', href: paths.dashboard.shop.root }, { name: 'Mis pedidos' }]}
        action={
          <Button variant="soft" component={RouterLink} href={paths.dashboard.shop.root}>
            Ir a la tienda
          </Button>
        }
        sx={{ mb: { xs: 2, md: 3 } }}
      />
      {content()}
    </DashboardContent>
  );
}
