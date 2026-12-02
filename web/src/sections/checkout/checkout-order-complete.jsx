import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Divider from '@mui/material/Divider';
import Typography from '@mui/material/Typography';

import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

// Payment key of the club (Bre-B) where the buyer sends the money of the order's charge (Daniel, 2026-11-25).
export const CLUB_PAYMENT_KEY = '@DAVINRM029';

// "Orden generada": the Sports Management shield with a check, the order code (001, 002...) and how to pay.
export function CheckoutOrderComplete({
  open,
  orderNumber,
  jerseyNumbers = [],
  onReset,
  onGoToPayments,
}) {
  const { t } = useTranslation();
  return (
    <Dialog
      fullWidth
      fullScreen
      open={open}
      PaperProps={{
        sx: {
          width: { md: `calc(100% - 48px)` },
          height: { md: `calc(100% - 48px)` },
        },
      }}
    >
      <Box
        gap={4}
        display="flex"
        alignItems="center"
        flexDirection="column"
        sx={{ py: 5, m: 'auto', maxWidth: 480, textAlign: 'center', px: { xs: 2, sm: 0 } }}
      >
        <Typography variant="h4">{t('label_order_generated')}</Typography>

        <Box sx={{ position: 'relative', width: 160, height: 160 }}>
          <Box
            component="img"
            alt="Sports Management"
            src="/logo.png"
            sx={{ width: 1, height: 1, objectFit: 'contain' }}
          />
          <Box
            sx={{
              right: 0,
              bottom: 4,
              width: 52,
              height: 52,
              display: 'flex',
              position: 'absolute',
              borderRadius: '50%',
              alignItems: 'center',
              justifyContent: 'center',
              color: 'common.white',
              bgcolor: 'success.main',
              border: (theme) => `4px solid ${theme.palette.background.paper}`,
            }}
          >
            <Iconify icon="eva:checkmark-fill" width={32} />
          </Box>
        </Box>

        <Typography variant="h6">{t('label_thanks_for_placing_order')}</Typography>

        {orderNumber && (
          <Box
            sx={{
              px: 3,
              py: 1.5,
              borderRadius: 1.5,
              bgcolor: (theme) => theme.palette.background.neutral,
            }}
          >
            <Typography variant="caption" sx={{ color: 'text.secondary', display: 'block' }}>
              {t('label_order_code')}
            </Typography>
            <Typography variant="h4">{orderNumber}</Typography>
          </Box>
        )}

        {!!jerseyNumbers?.length && (
          <Box
            sx={{
              px: 3,
              py: 1.5,
              borderRadius: 1.5,
              bgcolor: (theme) => theme.palette.background.neutral,
            }}
          >
            <Typography variant="caption" sx={{ color: 'text.secondary', display: 'block' }}>
              {t('label_jersey_number')}
            </Typography>
            <Typography variant="h4">{jerseyNumbers.join(', ')}</Typography>
          </Box>
        )}

        <Typography sx={{ color: 'text.secondary' }}>
          {t('label_order_payment_reminder_before')}{' '}
          <Box component="span" sx={{ color: 'text.primary', fontWeight: 'fontWeightBold' }}>
            {CLUB_PAYMENT_KEY}
          </Box>{' '}
          {t('label_order_payment_reminder_after')}
        </Typography>

        <Divider sx={{ width: 1, borderStyle: 'dashed' }} />

        <Box gap={2} display="flex" flexWrap="wrap" justifyContent="center">
          <Button
            size="large"
            color="inherit"
            variant="outlined"
            onClick={onReset}
            startIcon={<Iconify icon="eva:arrow-ios-back-fill" />}
          >
            {t('label_continue_shopping')}
          </Button>

          {onGoToPayments && (
            <Button
              size="large"
              variant="contained"
              onClick={onGoToPayments}
              startIcon={<Iconify icon="solar:bill-list-bold" />}
            >
              {t('label_order_go_to_payments')}
            </Button>
          )}
        </Box>
      </Box>
    </Dialog>
  );
}
