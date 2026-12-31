import { useState } from 'react';

import Button from '@mui/material/Button';
import Grid from '@mui/material/Unstable_Grid2';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { maxOrderQty } from 'src/utils/partner-shop';

import { Label } from 'src/components/label';

import { PartnerProductCard } from './partner-product-card';
import { BenefitOrderDialog } from './benefit-order-dialog';

// ----------------------------------------------------------------------

// Productos de aliados con "Pedir". Lo usan "Beneficios" y las secciones de aliados de la Tienda.
export function BenefitProductGrid({ items, showPartner }) {
  const router = useRouter();
  const [orderingId, setOrderingId] = useState(null);
  // El ítem vivo del catálogo: tras un 409 de stock el límite de cantidad se actualiza.
  const ordering = items.find((i) => i.product.id === orderingId) || null;

  return (
    <>
      <Grid container spacing={2}>
        {items.map((item) => {
          const soldOut = maxOrderQty(item.product) < 1;
          return (
            <Grid key={item.product.id} xs={6} sm={4} md={3}>
              <PartnerProductCard
                product={item.product}
                subtitle={showPartner ? item.partnerName : item.product.category}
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

      <BenefitOrderDialog
        item={ordering}
        onClose={() => setOrderingId(null)}
        onOrdered={() => router.push(paths.dashboard.benefits.myOrders)}
      />
    </>
  );
}
