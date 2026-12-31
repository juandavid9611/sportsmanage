import { useState } from 'react';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import LoadingButton from '@mui/lab/LoadingButton';

import { nextStatuses } from 'src/utils/partner-shop';

import { setPartnerOrderStatus } from 'src/actions/partner-shop';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { ConfirmDialog } from 'src/components/custom-dialog';

// ----------------------------------------------------------------------

// Botones del aliado para mover un pedido: el siguiente paso destacado, los demás suaves, cancelar con confirmación.
export function PartnerOrderStatusActions({ order }) {
  const [busy, setBusy] = useState(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const options = nextStatuses(order.status);
  if (!options.length) return null;

  const move = async (status) => {
    setBusy(status);
    try {
      const updated = await setPartnerOrderStatus(order.id, status);
      toast.success(`Pedido ${updated.number}: ${updated.statusLabel}. Le avisamos al jugador.`);
    } catch (error) {
      toast.error(error?.message || 'No se pudo cambiar el estado');
    } finally {
      setBusy(null);
    }
  };

  const forward = options.filter((s) => s.value !== 'cancelled');
  const [primary, ...rest] = forward;

  return (
    <>
      <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1 }}>
        {primary && (
          <LoadingButton
            size="small"
            variant="contained"
            loading={busy === primary.value}
            startIcon={<Iconify icon={primary.icon} />}
            onClick={() => move(primary.value)}
          >
            {primary.label}
          </LoadingButton>
        )}
        {rest.map((s) => (
          <LoadingButton
            key={s.value}
            size="small"
            variant="soft"
            loading={busy === s.value}
            onClick={() => move(s.value)}
          >
            {s.label}
          </LoadingButton>
        ))}
        <Button size="small" variant="soft" color="error" onClick={() => setConfirmCancel(true)}>
          Cancelar
        </Button>
      </Stack>

      <ConfirmDialog
        open={confirmCancel}
        onClose={() => setConfirmCancel(false)}
        title={`Cancelar el pedido ${order.number}`}
        content="El jugador verá el pedido como cancelado y las unidades vuelven a tu stock. No se puede deshacer."
        action={
          <Button
            variant="contained"
            color="error"
            onClick={() => {
              setConfirmCancel(false);
              move('cancelled');
            }}
          >
            Cancelar pedido
          </Button>
        }
      />
    </>
  );
}
