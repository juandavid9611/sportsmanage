import { useForm } from 'react-hook-form';
import { useEffect, useCallback } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Link from '@mui/material/Link';
import Stack from '@mui/material/Stack';
import Rating from '@mui/material/Rating';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import MenuItem from '@mui/material/MenuItem';
import Typography from '@mui/material/Typography';
import { formHelperTextClasses } from '@mui/material/FormHelperText';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { fCurrency, fShortenNumber } from 'src/utils/format-number';
import { getLivePrice, hasSalePrice } from 'src/utils/product-price';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { Form, Field } from 'src/components/hook-form';

import { IncrementerButton } from './components/incrementer-button';

// ----------------------------------------------------------------------

const INVENTORY_TYPE_LABEL = {
  'in stock': 'label_in_stock',
  'low stock': 'label_low_stock',
  'out of stock': 'label_out_of_stock',
};

export function ProductDetailsSummary({
  items,
  product,
  onAddCart,
  onGotoStep,
  disableActions,
  ...other
}) {
  const { t } = useTranslation();
  const router = useRouter();

  const {
    id,
    sku,
    name,
    price,
    coverUrl,
    newLabel,
    available,
    saleLabel,
    totalRatings,
    totalReviews,
    inventoryType,
    subDescription,
  } = product;

  const colors = product.colors ?? [];
  const sizes = product.sizes ?? [];
  const sleeves = product.sleeves ?? [];
  const personalizable = !!product.personalizable;

  const onSale = hasSalePrice(product);
  const livePrice = getLivePrice(product);

  const existProduct = !!items?.length && items.map((item) => item.id).includes(id);

  const isMaxQuantity =
    !!items?.length &&
    items.filter((item) => item.id === id).map((item) => item.quantity)[0] >= available;

  const defaultValues = {
    id,
    sku,
    name,
    coverUrl,
    available,
    price: livePrice, // live (discounted) price, display only: the server recomputes totals
    colors: colors[0] ?? '',
    size: sizes[0] ?? '',
    sleeve: sleeves[0] ?? '',
    jerseyName: '',
    jerseyNumber: '',
    notes: '',
    quantity: available < 1 ? 0 : 1,
  };

  const methods = useForm({ defaultValues });

  const { reset, watch, setValue, handleSubmit } = methods;

  const values = watch();

  useEffect(() => {
    if (product) {
      reset(defaultValues);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [product]);

  // The supplier needs a name or number to print on personalised garments.
  const missingPersonalization = (data) => {
    if (personalizable && !data.jerseyName?.trim() && !data.jerseyNumber?.trim()) {
      toast.error(t('label_personalization_required'));
      return true;
    }
    return false;
  };

  const onSubmit = handleSubmit(async (data) => {
    if (missingPersonalization(data)) return;
    try {
      if (!existProduct) {
        onAddCart?.({
          ...data,
          colors: data.colors ? [data.colors] : [],
          subtotal: data.price * data.quantity,
        });
      }
      onGotoStep?.(0);
      router.push(paths.dashboard.shop.checkout);
    } catch (error) {
      console.error(error);
    }
  });

  const handleAddCart = useCallback(() => {
    if (missingPersonalization(values)) return;
    try {
      onAddCart?.({
        ...values,
        colors: values.colors ? [values.colors] : [],
        subtotal: values.price * values.quantity,
      });
    } catch (error) {
      console.error(error);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onAddCart, values, personalizable]);

  const renderPrice = (
    <Box sx={{ typography: 'h5' }}>
      {onSale && (
        <Box
          component="span"
          sx={{ color: 'text.disabled', textDecoration: 'line-through', mr: 0.5 }}
        >
          {fCurrency(price)}
        </Box>
      )}

      {fCurrency(livePrice)}
    </Box>
  );

  const renderShare = (
    <Stack direction="row" spacing={3} justifyContent="center">
      <Link
        variant="subtitle2"
        sx={{ color: 'text.secondary', display: 'inline-flex', alignItems: 'center' }}
      >
        <Iconify icon="mingcute:add-line" width={16} sx={{ mr: 1 }} />
        {t('label_compare')}
      </Link>

      <Link
        variant="subtitle2"
        sx={{ color: 'text.secondary', display: 'inline-flex', alignItems: 'center' }}
      >
        <Iconify icon="solar:heart-bold" width={16} sx={{ mr: 1 }} />
        {t('label_favorite')}
      </Link>

      <Link
        variant="subtitle2"
        sx={{ color: 'text.secondary', display: 'inline-flex', alignItems: 'center' }}
      >
        <Iconify icon="solar:share-bold" width={16} sx={{ mr: 1 }} />
        {t('label_share')}
      </Link>
    </Stack>
  );

  const renderColorOptions = !!colors.length && (
    <Stack direction="row">
      <Typography variant="subtitle2" sx={{ flexGrow: 1 }}>
        {t('label_jersey_location')}
      </Typography>

      <Field.Select name="colors" size="small" sx={{ maxWidth: 140 }}>
        {colors.map((color) => (
          <MenuItem key={color} value={color}>
            {color}
          </MenuItem>
        ))}
      </Field.Select>
    </Stack>
  );

  const renderSizeOptions = !!sizes.length && (
    <Stack direction="row">
      <Typography variant="subtitle2" sx={{ flexGrow: 1 }}>
        {t('word_size')}
      </Typography>

      <Field.Select
        name="size"
        size="small"
        helperText={
          <Link underline="always" color="textPrimary">
            {t('label_size_chart')}
          </Link>
        }
        sx={{
          maxWidth: 88,
          [`& .${formHelperTextClasses.root}`]: { mx: 0, mt: 1, textAlign: 'right' },
        }}
      >
        {sizes.map((size) => (
          <MenuItem key={size} value={size}>
            {size}
          </MenuItem>
        ))}
      </Field.Select>
    </Stack>
  );

  const renderSleeveOptions = !!sleeves.length && (
    <Stack direction="row">
      <Typography variant="subtitle2" sx={{ flexGrow: 1 }}>
        {t('label_sleeve')}
      </Typography>

      <Field.Select name="sleeve" size="small" sx={{ maxWidth: 140 }}>
        {sleeves.map((sleeve) => (
          <MenuItem key={sleeve} value={sleeve}>
            {sleeve}
          </MenuItem>
        ))}
      </Field.Select>
    </Stack>
  );

  const renderPersonalization = personalizable && (
    <Stack spacing={2}>
      <Typography variant="subtitle2">{t('label_personalization')}</Typography>

      <Field.Text
        name="jerseyName"
        size="small"
        label={t('label_jersey_name')}
        inputProps={{ maxLength: 20 }}
      />

      <Field.Text
        name="jerseyNumber"
        size="small"
        label={t('label_jersey_number')}
        inputProps={{ maxLength: 3, inputMode: 'numeric', pattern: '[0-9]*' }}
        onChange={(event) =>
          setValue('jerseyNumber', event.target.value.replace(/\D/g, '').slice(0, 3))
        }
      />
    </Stack>
  );

  const renderNotes = (
    <Field.Text
      name="notes"
      size="small"
      multiline
      minRows={2}
      label={t('label_order_item_notes')}
      placeholder={t('label_order_item_notes_placeholder')}
      inputProps={{ maxLength: 200 }}
    />
  );

  const renderQuantity = (
    <Stack direction="row">
      <Typography variant="subtitle2" sx={{ flexGrow: 1 }}>
        {t('word_quantity')}
      </Typography>

      <Stack spacing={1}>
        <IncrementerButton
          name="quantity"
          quantity={values.quantity}
          disabledDecrease={values.quantity <= 1}
          disabledIncrease={values.quantity >= available}
          onIncrease={() => setValue('quantity', values.quantity + 1)}
          onDecrease={() => setValue('quantity', values.quantity - 1)}
        />

        <Typography variant="caption" component="div" sx={{ textAlign: 'right' }}>
          {t('label_available')}: {available}
        </Typography>
      </Stack>
    </Stack>
  );

  const renderActions = (
    <Stack direction="row" spacing={2}>
      <Button
        fullWidth
        disabled={isMaxQuantity || disableActions}
        size="large"
        color="warning"
        variant="contained"
        startIcon={<Iconify icon="solar:cart-plus-bold" width={24} />}
        onClick={handleAddCart}
        sx={{ whiteSpace: 'nowrap' }}
      >
        {t('label_add_to_cart')}
      </Button>

      <Button fullWidth size="large" type="submit" variant="contained" disabled={disableActions}>
        {t('label_buy_now')}
      </Button>
    </Stack>
  );

  const renderSubDescription = (
    <Typography variant="body2" sx={{ color: 'text.secondary' }}>
      {subDescription}
    </Typography>
  );

  const renderRating = (
    <Stack direction="row" alignItems="center" sx={{ color: 'text.disabled', typography: 'body2' }}>
      <Rating size="small" value={totalRatings ?? 0} precision={0.1} readOnly sx={{ mr: 1 }} />
      {`(${fShortenNumber(totalReviews ?? 0)} ${t('label_reviews_lowercase')})`}
    </Stack>
  );

  const renderLabels = (newLabel?.enabled || saleLabel?.enabled) && (
    <Stack direction="row" alignItems="center" spacing={1}>
      {newLabel?.enabled && <Label color="info">{newLabel.content}</Label>}
      {saleLabel?.enabled && <Label color="error">{saleLabel.content}</Label>}
    </Stack>
  );

  const renderInventoryType = (
    <Box
      component="span"
      sx={{
        typography: 'overline',
        color:
          (inventoryType === 'out of stock' && 'error.main') ||
          (inventoryType === 'low stock' && 'warning.main') ||
          'success.main',
      }}
    >
      {INVENTORY_TYPE_LABEL[inventoryType] ? t(INVENTORY_TYPE_LABEL[inventoryType]) : inventoryType}
    </Box>
  );

  return (
    <Form methods={methods} onSubmit={onSubmit}>
      <Stack spacing={3} sx={{ pt: 3 }} {...other}>
        <Stack spacing={2} alignItems="flex-start">
          {renderLabels}

          {renderInventoryType}

          <Typography variant="h5">{name}</Typography>

          {renderRating}

          {renderPrice}

          {renderSubDescription}
        </Stack>

        <Divider sx={{ borderStyle: 'dashed' }} />

        {renderColorOptions}

        {renderSizeOptions}

        {renderSleeveOptions}

        {renderPersonalization}

        {renderNotes}

        {renderQuantity}

        <Divider sx={{ borderStyle: 'dashed' }} />

        {renderActions}

        {renderShare}
      </Stack>
    </Form>
  );
}
