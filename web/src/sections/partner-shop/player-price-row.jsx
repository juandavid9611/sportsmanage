import { useState, useEffect } from 'react';

import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import InputAdornment from '@mui/material/InputAdornment';

import { fCurrency } from 'src/utils/format-number';
import {
  isPaused,
  clubMargin,
  needsApproval,
  agreementPrice,
  playerPriceError,
} from 'src/utils/partner-shop';

import { setPlayerPrice } from 'src/actions/partner-shop';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';

// ----------------------------------------------------------------------

// Un producto de un aliado con sus tres precios. El admin escribe el precio al jugador y ve la ganancia al instante.
export function PlayerPriceRow({ item }) {
  const { product, partnerName } = item;
  const pending = needsApproval(product);
  const saved = product.playerPrice ?? product.clubPrice;
  const [value, setValue] = useState(String(saved));
  const [saving, setSaving] = useState(false);

  // Si el precio cambia en el servidor (lo guardó otro admin o el aliado cambió el suyo), se muestra el nuevo.
  useEffect(() => {
    setValue(String(saved));
  }, [saved]);

  const error = playerPriceError(product, value);
  const { discount } = agreementPrice({ price: product.price, priceSale: Number(value) });
  const unchanged = !pending && Number(value) === product.playerPrice;

  const save = async () => {
    setSaving(true);
    try {
      await setPlayerPrice(item, Number(value));
      toast.success(pending ? 'Aprobado: ya sale en la Tienda' : 'Precio actualizado');
    } catch (err) {
      toast.error(err?.message || 'No se pudo guardar el precio');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card sx={{ p: { xs: 2, md: 2.5 } }}>
      <Stack
        direction={{ xs: 'column', md: 'row' }}
        spacing={2}
        alignItems={{ xs: 'stretch', md: 'flex-start' }}
      >
        <Stack spacing={0.75} sx={{ flexGrow: 1, minWidth: 0 }}>
          <Stack direction="row" spacing={1} alignItems="center">
            <Typography variant="subtitle1" noWrap>
              {product.name}
            </Typography>
            <Label color={pending ? 'warning' : 'success'} variant="soft">
              {pending ? 'Por aprobar' : 'Aprobado'}
            </Label>
            {isPaused(product) && <Label variant="soft">Pausado</Label>}
          </Stack>
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            {partnerName}
          </Typography>
          <Typography variant="body2">
            Precio normal: {fCurrency(product.price)} · Para el club: {fCurrency(product.clubPrice)}
          </Typography>
        </Stack>

        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          spacing={1.5}
          alignItems={{ xs: 'stretch', sm: 'flex-start' }}
          sx={{ flexShrink: 0 }}
        >
          <TextField
            size="small"
            type="number"
            label="Precio al jugador"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            error={!!error}
            helperText={
              error ||
              `Ganancia del club: ${fCurrency(clubMargin(product, value)) || '$0'} · Descuento: ${discount}%`
            }
            InputProps={{ startAdornment: <InputAdornment position="start">$</InputAdornment> }}
            sx={{ width: { sm: 300 } }}
          />
          <LoadingButton
            variant="contained"
            loading={saving}
            disabled={!!error || unchanged}
            onClick={save}
            sx={{ height: 40, minWidth: 96 }}
          >
            {pending ? 'Aprobar' : 'Guardar'}
          </LoadingButton>
        </Stack>
      </Stack>
    </Card>
  );
}
