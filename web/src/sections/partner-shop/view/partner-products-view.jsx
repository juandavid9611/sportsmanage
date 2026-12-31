import { useState } from 'react';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Grid from '@mui/material/Unstable_Grid2';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';

import { fCurrency } from 'src/utils/format-number';
import {
  isPaused,
  stockLabel,
  clubMargin,
  isUnlimited,
  asPlayerSees,
  needsApproval,
} from 'src/utils/partner-shop';

import { DashboardContent } from 'src/layouts/dashboard';
import {
  deletePartnerProduct,
  setPartnerProductPaused,
  useGetMyPartnerProducts,
} from 'src/actions/partner-shop';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { ConfirmDialog } from 'src/components/custom-dialog';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { PartnerProductCard } from '../partner-product-card';
import { PartnerProductDialog } from '../partner-product-dialog';

// ----------------------------------------------------------------------

export function PartnerProductsView() {
  const { products, productsLoading, productsError } = useGetMyPartnerProducts();
  const [editing, setEditing] = useState(null); // null cerrado, {} nuevo, producto editar
  const [deleting, setDeleting] = useState(null);

  const run = async (fn, ok) => {
    try {
      await fn();
      toast.success(ok);
    } catch (error) {
      toast.error(error?.message || 'No se pudo completar');
    }
  };

  const content = () => {
    if (productsLoading) return <LoadingScreen />;
    if (productsError)
      return (
        <EmptyContent
          filled
          title="No se pudieron cargar tus productos"
          description={productsError.message}
        />
      );
    if (!products.length)
      return (
        <EmptyContent
          filled
          title="Aún no tienes productos"
          description="Publica tu primer producto con el precio del convenio para los jugadores del club."
          action={
            <Button variant="contained" sx={{ mt: 2 }} onClick={() => setEditing({})}>
              Nuevo producto
            </Button>
          }
          sx={{ py: 10 }}
        />
      );
    return (
      <Grid container spacing={2}>
        {products.map((product) => {
          const paused = isPaused(product);
          const pending = needsApproval(product);
          const soldOut = !isUnlimited(product) && !product.available;
          return (
            <Grid key={product.id} xs={6} sm={4} md={3}>
              <PartnerProductCard
                product={asPlayerSees(product)}
                badge={
                  (paused && (
                    <Label variant="filled" color="default">
                      Pausado
                    </Label>
                  )) ||
                  (pending && (
                    <Label variant="filled" color="info">
                      Por aprobar
                    </Label>
                  )) ||
                  (soldOut && (
                    <Label variant="filled" color="warning">
                      Agotado
                    </Label>
                  ))
                }
                subtitle={`${product.category} · ${stockLabel(product)}`}
                footer={
                  <Stack spacing={0.5}>
                    <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                      Recibes {fCurrency(product.clubPrice)}
                      {pending
                        ? '. El club aún no aprueba el precio al jugador.'
                        : ` · Club ${fCurrency(clubMargin(product)) || '$0'}`}
                    </Typography>
                    <Stack direction="row" spacing={0.5} justifyContent="flex-end">
                      <IconButton
                        size="small"
                        title={paused ? 'Reanudar' : 'Pausar'}
                        onClick={() =>
                          run(
                            () => setPartnerProductPaused(product.id, !paused),
                            paused ? 'Producto visible de nuevo' : 'Producto pausado'
                          )
                        }
                      >
                        <Iconify icon={paused ? 'solar:play-bold' : 'solar:pause-bold'} />
                      </IconButton>
                      <IconButton size="small" title="Editar" onClick={() => setEditing(product)}>
                        <Iconify icon="solar:pen-bold" />
                      </IconButton>
                      <IconButton
                        size="small"
                        color="error"
                        title="Eliminar"
                        onClick={() => setDeleting(product)}
                      >
                        <Iconify icon="solar:trash-bin-trash-bold" />
                      </IconButton>
                    </Stack>
                  </Stack>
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
        heading="Mis productos"
        links={[{ name: 'Inicio', href: paths.partnerPortal.root }, { name: 'Mis productos' }]}
        action={
          <Button
            variant="contained"
            startIcon={<Iconify icon="mingcute:add-line" />}
            onClick={() => setEditing({})}
          >
            Nuevo
          </Button>
        }
        sx={{ mb: { xs: 2, md: 3 } }}
      />
      <Typography variant="body2" sx={{ color: 'text.secondary', mb: 3 }}>
        Los jugadores del club ven tus productos activos en la Tienda y te envían pedidos. Tú les
        cobras el precio al jugador y le entregas al club la diferencia con tu precio.
      </Typography>

      {content()}

      {editing && (
        <PartnerProductDialog
          open
          product={editing.id ? products.find((p) => p.id === editing.id) || editing : null}
          onSaved={(saved) => setEditing(saved)}
          onClose={() => setEditing(null)}
        />
      )}

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        title="Eliminar producto"
        content={`¿Eliminar “${deleting?.name}”? Los pedidos que ya tiene se conservan. Si solo quieres ocultarlo por un tiempo, mejor páusalo.`}
        action={
          <Button
            variant="contained"
            color="error"
            onClick={async () => {
              const { id } = deleting;
              setDeleting(null);
              await run(() => deletePartnerProduct(id), 'Producto eliminado');
            }}
          >
            Eliminar
          </Button>
        }
      />
    </DashboardContent>
  );
}
