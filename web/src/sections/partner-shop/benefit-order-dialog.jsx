import { useState, useEffect } from 'react';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Alert from '@mui/material/Alert';
import Dialog from '@mui/material/Dialog';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import TextField from '@mui/material/TextField';
import { useTheme } from '@mui/material/styles';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import useMediaQuery from '@mui/material/useMediaQuery';
import DialogContent from '@mui/material/DialogContent';
import DialogActions from '@mui/material/DialogActions';
import FormControlLabel from '@mui/material/FormControlLabel';

import { fCurrency } from 'src/utils/format-number';
import { maxOrderQty, agreementPrice, contactConsentText } from 'src/utils/partner-shop';

import { createBenefitOrder } from 'src/actions/partner-shop';
import { useWorkspace } from 'src/workspace/workspace-provider';

import { Image } from 'src/components/image';
import { toast } from 'src/components/snackbar';

import { IncrementerButton } from 'src/sections/product/components/incrementer-button';

// ----------------------------------------------------------------------

// Pedir un producto a un aliado. No hay pago en línea: el aliado recibe el pedido con el nombre, el equipo y el
// contacto del jugador (que lo autoriza aquí) y coordina el pago y la entrega.
export function BenefitOrderDialog({ item, onClose, onOrdered }) {
  const theme = useTheme();
  const fullScreen = useMediaQuery(theme.breakpoints.down('sm'));
  const { selectedWorkspace } = useWorkspace();
  const [quantity, setQuantity] = useState(1);
  const [notes, setNotes] = useState('');
  const [consent, setConsent] = useState(false);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    setQuantity(1);
    setNotes('');
    setConsent(false);
  }, [item?.product?.id]);

  const max = item ? maxOrderQty(item.product) : 0;
  useEffect(() => {
    if (max >= 1) setQuantity((q) => Math.min(q, max)); // el stock bajó mientras pedía
  }, [max]);

  if (!item) return null;
  const { product, partnerName, partnerId } = item;
  const { final } = agreementPrice(product);

  const submit = async () => {
    setSending(true);
    try {
      const order = await createBenefitOrder({
        partnerId,
        workspaceId: selectedWorkspace?.id,
        // Con el precio que la persona está viendo: si cambió, el API responde 409 y el diálogo se pone al día.
        lines: [{ productId: product.id, quantity, unitPrice: final }],
        notes: notes.trim() || undefined,
        contactConsent: true,
      });
      toast.success(`Pedido ${order.number} enviado a ${partnerName}`);
      onOrdered?.(order);
      onClose();
    } catch (error) {
      toast.error(error?.message || 'No se pudo enviar el pedido');
    } finally {
      setSending(false);
    }
  };

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xs" fullScreen={fullScreen}>
      <DialogTitle>Pedir a {partnerName}</DialogTitle>

      <DialogContent>
        <Stack spacing={2.5}>
          <Stack direction="row" spacing={2} alignItems="center">
            {product.coverUrl && (
              <Box sx={{ width: 72, flexShrink: 0 }}>
                <Image
                  alt={product.name}
                  src={product.coverUrl}
                  ratio="1/1"
                  sx={{ borderRadius: 1 }}
                />
              </Box>
            )}
            <Stack spacing={0.5} sx={{ minWidth: 0 }}>
              <Typography variant="subtitle2">{product.name}</Typography>
              <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                {fCurrency(final)} c/u
              </Typography>
            </Stack>
          </Stack>

          {product.description && (
            <Typography
              variant="body2"
              sx={{ color: 'text.secondary', whiteSpace: 'pre-line' }}
              // La descripción del aliado es texto plano.
            >
              {product.description}
            </Typography>
          )}

          <Stack direction="row" alignItems="center" justifyContent="space-between">
            <Typography variant="subtitle2">Cantidad</Typography>
            <IncrementerButton
              quantity={quantity}
              onDecrease={() => setQuantity((q) => Math.max(1, q - 1))}
              onIncrease={() => setQuantity((q) => Math.min(max, q + 1))}
              disabledDecrease={quantity <= 1}
              disabledIncrease={quantity >= max}
            />
          </Stack>

          <TextField
            size="small"
            label="Nota para el aliado (opcional)"
            placeholder="Talla, sabor, horario para entregar..."
            value={notes}
            onChange={(e) => setNotes(e.target.value.slice(0, 500))}
            multiline
            minRows={2}
          />

          <Stack direction="row" justifyContent="space-between" alignItems="baseline">
            <Typography variant="subtitle1">Total</Typography>
            <Typography variant="h6">{fCurrency(final * quantity)}</Typography>
          </Stack>

          <Alert severity="info" variant="outlined">
            No pagas aquí. {partnerName} te contactará para coordinar el pago y la entrega.
          </Alert>

          <FormControlLabel
            control={<Checkbox checked={consent} onChange={(e) => setConsent(e.target.checked)} />}
            label={<Typography variant="body2">{contactConsentText(partnerName)}</Typography>}
            sx={{ alignItems: 'flex-start', '& .MuiCheckbox-root': { pt: 0.25 } }}
          />
        </Stack>
      </DialogContent>

      <DialogActions>
        <Button variant="soft" color="inherit" onClick={onClose}>
          Cancelar
        </Button>
        <LoadingButton
          variant="contained"
          loading={sending}
          disabled={!consent || max < 1}
          onClick={submit}
        >
          Enviar pedido
        </LoadingButton>
      </DialogActions>
    </Dialog>
  );
}
