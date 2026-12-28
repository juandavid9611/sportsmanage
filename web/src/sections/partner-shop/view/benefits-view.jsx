import { useMemo, useState } from 'react';

import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetBenefitPartners, useGetBenefitProducts } from 'src/actions/partner-shop';

import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { BenefitProductGrid } from '../benefit-product-grid';

// ----------------------------------------------------------------------

// "Beneficios": los productos de las empresas aliadas del club con el precio del convenio.
export function BenefitsView() {
  const { partners } = useGetBenefitPartners();
  const { items, itemsLoading, itemsError } = useGetBenefitProducts();
  const [partnerId, setPartnerId] = useState('all');

  const shown = useMemo(
    () => (partnerId === 'all' ? items : items.filter((i) => i.partnerId === partnerId)),
    [items, partnerId]
  );

  const content = () => {
    if (itemsLoading) return <LoadingScreen />;
    if (itemsError)
      return (
        <EmptyContent
          filled
          title="No se pudieron cargar los beneficios"
          description={itemsError.message}
        />
      );
    if (!shown.length)
      return (
        <EmptyContent
          filled
          title="Aún no hay beneficios"
          description="Cuando las empresas aliadas del club publiquen productos, los verás aquí."
          sx={{ py: 10 }}
        />
      );
    return <BenefitProductGrid items={shown} showPartner />;
  };

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading="Beneficios"
        links={[{ name: 'Inicio', href: paths.dashboard.root }, { name: 'Beneficios' }]}
        action={
          <Button
            variant="soft"
            component={RouterLink}
            href={paths.dashboard.benefits.myOrders}
            startIcon={<Iconify icon="solar:bag-4-bold-duotone" />}
          >
            Mis pedidos
          </Button>
        }
        sx={{ mb: { xs: 2, md: 3 } }}
      />

      <Typography variant="body2" sx={{ color: 'text.secondary', mb: 2 }}>
        Precios especiales de las empresas aliadas del club. Pides aquí y el aliado te contacta para
        el pago y la entrega.
      </Typography>

      {partners.length > 1 && (
        <Stack direction="row" spacing={1} sx={{ mb: 3, overflowX: 'auto', pb: 0.5 }}>
          {[{ id: 'all', name: 'Todas' }, ...partners].map((p) => (
            <Chip
              key={p.id}
              label={p.name}
              color={partnerId === p.id ? 'primary' : 'default'}
              variant={partnerId === p.id ? 'filled' : 'soft'}
              onClick={() => setPartnerId(p.id)}
            />
          ))}
        </Stack>
      )}

      {content()}
    </DashboardContent>
  );
}
