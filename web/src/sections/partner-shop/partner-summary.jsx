import Card from '@mui/material/Card';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Skeleton from '@mui/material/Skeleton';
import Grid from '@mui/material/Unstable_Grid2';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { fCurrency } from 'src/utils/format-number';

import { useGetPartnerSummary } from 'src/actions/partner-shop';

import { Iconify } from 'src/components/iconify';

import { SettlementList } from './settlement-list';

// ----------------------------------------------------------------------

function Stat({ icon, label, value, color }) {
  return (
    <Card sx={{ p: 2.5, height: 1 }}>
      <Stack spacing={1}>
        <Iconify icon={icon} width={28} sx={{ color: `${color}.main` }} />
        <Typography variant="h4">{value}</Typography>
        <Typography variant="body2" sx={{ color: 'text.secondary' }}>
          {label}
        </Typography>
      </Stack>
    </Card>
  );
}

// Resumen simple del aliado comercial: pedidos del mes, pendientes, vendido y lo más pedido.
export function PartnerSummary() {
  const { summary, summaryLoading, summaryError } = useGetPartnerSummary();

  if (summaryLoading) {
    return (
      <Grid container spacing={2}>
        {[0, 1, 2, 3].map((i) => (
          <Grid key={i} xs={6} md={3}>
            <Skeleton variant="rounded" height={132} />
          </Grid>
        ))}
      </Grid>
    );
  }

  if (summaryError || !summary) {
    return (
      <Alert severity="warning" variant="outlined">
        No se pudo cargar tu resumen{summaryError?.message ? `: ${summaryError.message}` : ''}. Tus
        pedidos siguen en “Pedidos”.
      </Alert>
    );
  }

  return (
    <Stack spacing={2}>
      <Grid container spacing={2}>
        <Grid xs={6} md={3}>
          <Stat
            icon="solar:cart-large-2-bold-duotone"
            color="primary"
            label="Pedidos este mes"
            value={summary.ordersThisMonth}
          />
        </Grid>
        <Grid xs={6} md={3}>
          <Stat
            icon="solar:inbox-in-bold-duotone"
            color="warning"
            label="Por atender"
            value={summary.openOrders}
          />
        </Grid>
        <Grid xs={6} md={3}>
          <Stat
            icon="solar:wad-of-money-bold-duotone"
            color="success"
            label="Vendido este mes"
            value={fCurrency(summary.soldThisMonth) || '$0'}
          />
        </Grid>
        <Grid xs={6} md={3}>
          <Stat
            icon="solar:chart-2-bold-duotone"
            color="info"
            label="Vendido en total"
            value={fCurrency(summary.soldTotal) || '$0'}
          />
        </Grid>
      </Grid>

      <Card sx={{ p: { xs: 2, md: 2.5 } }}>
        <Stack direction="row" alignItems="center" sx={{ mb: 1.5 }}>
          <Typography variant="subtitle1" sx={{ flexGrow: 1 }}>
            Lo más pedido
          </Typography>
          <Button
            size="small"
            variant="soft"
            component={RouterLink}
            href={paths.partnerPortal.orders}
          >
            Ver pedidos
          </Button>
        </Stack>
        {summary.topProducts.length ? (
          <Stack spacing={1}>
            {summary.topProducts.map((p, index) => (
              <Stack key={p.productId} direction="row" spacing={1.5} alignItems="center">
                <Typography variant="subtitle2" sx={{ color: 'text.disabled', width: 20 }}>
                  {index + 1}
                </Typography>
                <Typography variant="body2" sx={{ flexGrow: 1 }} noWrap>
                  {p.name}
                </Typography>
                <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                  {p.quantity} {p.quantity === 1 ? 'unidad' : 'unidades'}
                </Typography>
              </Stack>
            ))}
          </Stack>
        ) : (
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            Aún no hay pedidos. Publica productos en “Mis productos”.
          </Typography>
        )}
      </Card>

      {!!summary.settlements?.length && (
        <>
          <Typography variant="subtitle1" sx={{ pt: 1 }}>
            Cuentas con el club
          </Typography>
          <SettlementList settlements={summary.settlements} forPartner />
        </>
      )}
    </Stack>
  );
}
