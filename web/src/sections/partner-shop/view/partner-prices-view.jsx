import { useState } from 'react';

import Tab from '@mui/material/Tab';
import Tabs from '@mui/material/Tabs';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';

import { needsApproval } from 'src/utils/partner-shop';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetAdminPartnerProducts } from 'src/actions/partner-shop';

import { Label } from 'src/components/label';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { PlayerPriceRow } from '../player-price-row';

// ----------------------------------------------------------------------

// El admin pone el precio al jugador de cada producto de los aliados. Sin ese precio no sale en la Tienda.
export function PartnerPricesView() {
  const { items, itemsLoading, itemsError } = useGetAdminPartnerProducts();
  const [tab, setTab] = useState('all');

  const pending = items.filter((i) => needsApproval(i.product));
  const approved = items.filter((i) => !needsApproval(i.product));
  const lists = { all: [...pending, ...approved], pending, approved };
  const shown = lists[tab];

  const content = () => {
    if (itemsLoading) return <LoadingScreen />;
    if (itemsError)
      return (
        <EmptyContent
          filled
          title="No se pudieron cargar los productos"
          description={itemsError.message}
        />
      );
    return (
      <Stack spacing={2.5}>
        <Tabs value={tab} onChange={(_, value) => setTab(value)}>
          {[
            { value: 'all', label: 'Todos', color: 'default' },
            { value: 'pending', label: 'Por aprobar', color: 'warning' },
            { value: 'approved', label: 'Aprobados', color: 'success' },
          ].map((option) => (
            <Tab
              key={option.value}
              value={option.value}
              label={option.label}
              iconPosition="end"
              icon={
                <Label variant={tab === option.value ? 'filled' : 'soft'} color={option.color}>
                  {lists[option.value].length}
                </Label>
              }
            />
          ))}
        </Tabs>
        {shown.length ? (
          shown.map((item) => <PlayerPriceRow key={item.product.id} item={item} />)
        ) : (
          <EmptyContent
            filled
            title={tab === 'pending' ? 'Nada por aprobar' : 'Aún no hay productos'}
            description="Cuando un aliado publique un producto, aparecerá aquí."
            sx={{ py: 8 }}
          />
        )}
      </Stack>
    );
  };

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading="Productos y precios"
        links={[
          { name: 'Aliados', href: paths.dashboard.partners.root },
          { name: 'Productos y precios' },
        ]}
        sx={{ mb: { xs: 2, md: 3 } }}
      />
      <Typography variant="body2" sx={{ color: 'text.secondary', mb: 3 }}>
        Pon el precio que paga el jugador. La diferencia con el precio para el club es la ganancia
        del club. Un producto sale en la Tienda solo cuando apruebas su precio.
      </Typography>
      {content()}
    </DashboardContent>
  );
}
