import { useTranslation } from 'react-i18next';

import Card from '@mui/material/Card';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Grid from '@mui/material/Unstable_Grid2';
import CardHeader from '@mui/material/CardHeader';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { needsJerseyNumber, cartJerseyProblems } from 'src/utils/jersey-numbers';

import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetJerseyNumbers } from 'src/actions/jersey-numbers';

import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';

import { useCheckoutContext } from './context';
import { CheckoutSummary } from './checkout-summary';
import { CheckoutCartProductList } from './checkout-cart-product-list';

// ----------------------------------------------------------------------

export function CheckoutCart() {
  const { t } = useTranslation();
  const checkout = useCheckoutContext();
  const { selectedWorkspace } = useWorkspace();

  const empty = !checkout.items.length;
  const hasCombos = checkout.items.some(needsJerseyNumber);

  // The numbers of the category the buyer is shopping in (the active workspace).
  const { jerseyNumbers, jerseyNumbersLoading, jerseyNumbersError } = useGetJerseyNumbers(
    hasCombos ? selectedWorkspace?.id : null
  );
  const problems = cartJerseyProblems(checkout.items, jerseyNumbers);
  const jersey = {
    board: jerseyNumbers,
    loading: jerseyNumbersLoading,
    error: jerseyNumbersError,
    blocked: problems.blocked,
    workspaceName: selectedWorkspace?.name,
    noWorkspace: !selectedWorkspace?.id,
  };

  return (
    <Grid container spacing={3}>
      <Grid xs={12} md={8}>
        <Card sx={{ mb: 3 }}>
          <CardHeader
            title={
              <Typography variant="h6">
                {t('label_cart')}
                <Typography component="span" sx={{ color: 'text.secondary' }}>
                  &nbsp;({checkout.totalItems} {t('label_items_lowercase')})
                </Typography>
              </Typography>
            }
            sx={{ mb: 3 }}
          />

          {empty ? (
            <EmptyContent
              title={t('label_cart_is_empty')}
              description={t('label_cart_empty_body')}
              imgUrl="/assets/icons/empty/ic-cart.svg"
              sx={{ pt: 5, pb: 10 }}
            />
          ) : (
            <CheckoutCartProductList
              products={checkout.items}
              jersey={jersey}
              onChangeJerseyNumber={checkout.onSetJerseyNumber}
              onDelete={checkout.onDeleteCart}
              onIncreaseQuantity={checkout.onIncreaseQuantity}
              onDecreaseQuantity={checkout.onDecreaseQuantity}
            />
          )}
        </Card>

        <Button
          component={RouterLink}
          href={paths.dashboard.shop.root}
          color="inherit"
          startIcon={<Iconify icon="eva:arrow-ios-back-fill" />}
        >
          {t('label_continue_shopping')}
        </Button>
      </Grid>

      <Grid xs={12} md={4}>
        <CheckoutSummary
          items={checkout.items}
          total={checkout.total}
          discount={checkout.discount}
          subtotal={checkout.subtotal}
        />

        {!empty && hasCombos && !problems.ok && (
          <Alert severity="warning" sx={{ mb: 2 }}>
            {problems.blocked.length
              ? t('label_jersey_cart_blocked')
              : t('label_jersey_cart_missing', { category: selectedWorkspace?.name || '' })}
          </Alert>
        )}

        <Button
          fullWidth
          size="large"
          type="submit"
          variant="contained"
          disabled={empty || !problems.ok}
          onClick={checkout.onNextStep}
        >
          {t('label_generate_order')}
        </Button>
      </Grid>
    </Grid>
  );
}
