import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import CardHeader from '@mui/material/CardHeader';
import Typography from '@mui/material/Typography';

import { fCurrency } from 'src/utils/format-number';
import { orderJerseyNumbers } from 'src/utils/jersey-numbers';

import { Iconify } from 'src/components/iconify';

import { summaryWithSavings } from './checkout-savings';

// ----------------------------------------------------------------------

export function CheckoutSummary({ total, onEdit, discount, subtotal, shipping, items }) {
  const { t } = useTranslation();
  // With the cart lines, the sale prices of products/combos show as a discount (display only: the total is the
  // same the API charges).
  const shown = items
    ? summaryWithSavings({ items, subtotal, discount, shipping: shipping || 0 })
    : { subtotal, discount, total };
  const jerseyNumbers = orderJerseyNumbers({ items });

  return (
    <Card sx={{ mb: 3 }}>
      <CardHeader
        title={t('label_order_summary')}
        action={
          onEdit && (
            <Button size="small" onClick={onEdit} startIcon={<Iconify icon="solar:pen-bold" />}>
              {t('edit')}
            </Button>
          )
        }
      />

      <Stack spacing={2} sx={{ p: 3 }}>
        {!!jerseyNumbers.length && (
          <Box display="flex">
            <Typography
              component="span"
              variant="body2"
              sx={{ flexGrow: 1, color: 'text.secondary' }}
            >
              {t('label_jersey_number')}
            </Typography>
            <Typography component="span" variant="subtitle2">
              {jerseyNumbers.join(', ')}
            </Typography>
          </Box>
        )}

        <Box display="flex">
          <Typography
            component="span"
            variant="body2"
            sx={{ flexGrow: 1, color: 'text.secondary' }}
          >
            {t('label_subtotal')}
          </Typography>
          <Typography component="span" variant="subtitle2">
            {fCurrency(shown.subtotal)}
          </Typography>
        </Box>

        <Box display="flex">
          <Typography
            component="span"
            variant="body2"
            sx={{ flexGrow: 1, color: 'text.secondary' }}
          >
            {t('label_discount')}
          </Typography>
          <Typography component="span" variant="subtitle2">
            {shown.discount ? (
              <Box component="span" sx={{ color: 'success.main' }}>
                {fCurrency(-shown.discount)}
              </Box>
            ) : (
              '-'
            )}
          </Typography>
        </Box>

        <Divider sx={{ borderStyle: 'dashed' }} />

        <Box display="flex">
          <Typography component="span" variant="subtitle1" sx={{ flexGrow: 1 }}>
            {t('total')}
          </Typography>

          <Box sx={{ textAlign: 'right' }}>
            <Typography
              component="span"
              variant="subtitle1"
              sx={{ display: 'block', color: 'error.main' }}
            >
              {fCurrency(shown.total)}
            </Typography>
            <Typography variant="caption" sx={{ fontStyle: 'italic' }}>
              {t('label_vat_included_if_applicable')}
            </Typography>
          </Box>
        </Box>
      </Stack>
    </Card>
  );
}
