import { useMemo, useState } from 'react';

import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Grid from '@mui/material/Unstable_Grid2';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';
import { RouterLink } from 'src/routes/components';

import { maxOrderQty } from 'src/utils/partner-shop';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetBenefitPartners, useGetBenefitProducts } from 'src/actions/partner-shop';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { PartnerProductCard } from '../partner-product-card';
import { BenefitOrderDialog } from '../benefit-order-dialog';

// ----------------------------------------------------------------------

// "Beneficios": los productos de las empresas aliadas del club con el precio del convenio.
export function BenefitsView() {
  const router = useRouter();
  const { partners } = useGetBenefitPartners();
  const { items, itemsLoading, itemsError } = useGetBenefitProducts();
  const [partnerId, setPartnerId] = useState('all');
  const [orderingId, setOrderingId] = useState(null);
  // El ítem vivo del catálogo: tras un 409 de stock el límite de cantidad se actualiza.
  const ordering = items.find((i) => i.product.id === orderingId) || null;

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
    return (
      <Grid container spacing={2}>
        {shown.map((item) => {
          const soldOut = maxOrderQty(item.product) < 1;
          return (
            <Grid key={item.product.id} xs={6} sm={4} md={3}>
              <PartnerProductCard
                product={item.product}
                subtitle={item.partnerName}
                badge={
                  soldOut && (
                    <Label variant="filled" color="default">
                      Agotado
                    </Label>
                  )
                }
                footer={
                  <Button
                    fullWidth
                    size="small"
                    variant="contained"
                    disabled={soldOut}
                    onClick={() => setOrderingId(item.product.id)}
                  >
                    Pedir
                  </Button>
                }
              />
            </Grid>
          );
        })}
      </Grid>
    );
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

      <BenefitOrderDialog
        item={ordering}
        onClose={() => setOrderingId(null)}
        onOrdered={() => router.push(paths.dashboard.benefits.myOrders)}
      />
    </DashboardContent>
  );
}
