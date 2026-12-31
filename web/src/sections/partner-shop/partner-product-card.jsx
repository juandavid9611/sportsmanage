import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

import { fCurrency } from 'src/utils/format-number';
import { agreementPrice } from 'src/utils/partner-shop';

import { Label } from 'src/components/label';
import { Image } from 'src/components/image';
import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

// Tarjeta de producto de un aliado: foto, nombre, precio normal tachado y precio del convenio.
// `badge` arriba a la izquierda (pausado, agotado...), `subtitle` (aliado o stock) y `footer` (acciones).
export function PartnerProductCard({ product, badge, subtitle, footer }) {
  const { price, final, discount } = agreementPrice(product);

  return (
    <Card sx={{ height: 1, display: 'flex', flexDirection: 'column' }}>
      <Box sx={{ position: 'relative', p: 1 }}>
        {(badge || discount > 0) && (
          <Stack
            direction="row"
            spacing={1}
            sx={{ position: 'absolute', zIndex: 9, top: 16, left: 16 }}
          >
            {badge}
            {discount > 0 && (
              <Label variant="filled" color="error">
                -{discount}%
              </Label>
            )}
          </Stack>
        )}
        {product.coverUrl ? (
          <Image alt={product.name} src={product.coverUrl} ratio="1/1" sx={{ borderRadius: 1.5 }} />
        ) : (
          <Box
            sx={{
              aspectRatio: '1/1',
              borderRadius: 1.5,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              bgcolor: (t) => t.palette.background.neutral,
            }}
          >
            <Iconify
              icon="solar:gallery-wide-bold-duotone"
              width={48}
              sx={{ color: 'text.disabled' }}
            />
          </Box>
        )}
      </Box>

      <Stack spacing={1} sx={{ p: 2, pt: 1, flexGrow: 1 }}>
        <Typography variant="subtitle2" sx={{ lineHeight: 1.4 }}>
          {product.name}
        </Typography>
        {subtitle && (
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            {subtitle}
          </Typography>
        )}
        <Stack direction="row" spacing={1} alignItems="baseline" sx={{ mt: 'auto' }}>
          <Typography variant="subtitle1">{fCurrency(final)}</Typography>
          {discount > 0 && (
            <Typography
              variant="body2"
              sx={{ color: 'text.disabled', textDecoration: 'line-through' }}
            >
              {fCurrency(price)}
            </Typography>
          )}
        </Stack>
        {footer}
      </Stack>
    </Card>
  );
}
