import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';

import Container from '@mui/material/Container';
import Grid from '@mui/material/Unstable_Grid2';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { PRODUCT_CHECKOUT_STEPS } from 'src/_mock/_product';

import { CheckoutCart } from '../checkout-cart';
import { useCheckoutContext } from '../context';
import { CheckoutSteps } from '../checkout-steps';
import { CheckoutPayment } from '../checkout-payment';
import { CheckoutOrderComplete } from '../checkout-order-complete';

// ----------------------------------------------------------------------

export function CheckoutView() {
  const { t } = useTranslation();
  const checkout = useCheckoutContext();
  const router = useRouter();

  useEffect(() => {
    checkout.initialStep();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <Container sx={{ mb: 10 }}>
      <Typography variant="h4" sx={{ my: { xs: 3, md: 5 } }}>
        {t('label_checkout')}
      </Typography>

      <Grid container justifyContent={checkout.completed ? 'center' : 'flex-start'}>
        <Grid xs={12} md={8}>
          <CheckoutSteps activeStep={checkout.activeStep} steps={PRODUCT_CHECKOUT_STEPS} />
        </Grid>
      </Grid>

      <>
        {checkout.activeStep === 0 && <CheckoutCart />}

        {/* No billing/address step: the cart goes straight to payment (pickup at the club). */}
        {checkout.activeStep === 1 && <CheckoutPayment />}

        {checkout.completed && (
          <CheckoutOrderComplete
            open
            orderNumber={checkout.lastOrderNumber}
            jerseyNumbers={checkout.lastJerseyNumbers}
            onReset={checkout.onReset}
            onGoToPayments={() => {
              const chargeId = checkout.lastPaymentRequestId;
              checkout.onReset();
              // Straight to the charge of this order to upload the receipt (else the list of payments).
              router.push(
                chargeId
                  ? paths.dashboard.admin.invoice.edit(chargeId)
                  : paths.dashboard.user.invoice.invoiceList
              );
            }}
          />
        )}
      </>
    </Container>
  );
}
