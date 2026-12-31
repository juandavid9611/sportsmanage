import { useMemo, useState } from 'react';

import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';

import { paths } from 'src/routes/paths';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetAllPartnerOrders } from 'src/actions/partner-shop';

import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { PartnerOrderList } from '../partner-order-list';

// ----------------------------------------------------------------------

// Vista institucional: todos los pedidos de los jugadores del club a todos los aliados (solo lectura).
export function PartnerShopAdminOrdersView() {
  const { orders, ordersLoading, ordersError } = useGetAllPartnerOrders();
  const [partnerId, setPartnerId] = useState('all');

  const partners = useMemo(() => {
    const byId = new Map(orders.map((o) => [o.partnerId, o.partnerName]));
    return [...byId.entries()].map(([id, name]) => ({ id, name }));
  }, [orders]);
  const shown = partnerId === 'all' ? orders : orders.filter((o) => o.partnerId === partnerId);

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
        key={partnerId}
        orders={shown}
        showBuyer
        showPartner
        emptyTitle="Sin pedidos a aliados"
        emptyText="Cuando los jugadores pidan a un aliado en la Tienda, los pedidos aparecerán aquí."
      />
    );
  };

  return (
    <DashboardContent maxWidth="md">
      <CustomBreadcrumbs
        heading="Pedidos a aliados"
        links={[{ name: 'Aliados', href: paths.dashboard.partners.root }, { name: 'Pedidos' }]}
        action={
          partners.length > 1 && (
            <TextField
              select
              size="small"
              label="Aliado"
              value={partnerId}
              onChange={(e) => setPartnerId(e.target.value)}
              sx={{ minWidth: 180 }}
            >
              <MenuItem value="all">Todos</MenuItem>
              {partners.map((p) => (
                <MenuItem key={p.id} value={p.id}>
                  {p.name}
                </MenuItem>
              ))}
            </TextField>
          )
        }
        sx={{ mb: { xs: 2, md: 3 } }}
      />
      {content()}
    </DashboardContent>
  );
}
