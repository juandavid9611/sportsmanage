import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { useState, useEffect, useCallback } from 'react';

import Box from '@mui/material/Box';
import Link from '@mui/material/Link';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import MenuItem from '@mui/material/MenuItem';
import Typography from '@mui/material/Typography';
import { formHelperTextClasses } from '@mui/material/FormHelperText';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { fCurrency } from 'src/utils/format-number';
import { showsStock } from 'src/utils/product-stock';
import { getLivePrice, hasSalePrice } from 'src/utils/product-price';
import {
  jerseyChoiceFor,
  withJerseyNumber,
  jerseyNumberError,
  chooseJerseyNumber,
} from 'src/utils/jersey-numbers';

import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetJerseyNumbers } from 'src/actions/jersey-numbers';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';
import { Form, Field } from 'src/components/hook-form';

import { IncrementerButton } from './components/incrementer-button';
import { ComboIncludes, ProductComboForm } from './product-combo-form';
import {
  isCombo,
  comboLineId,
  emptySelections,
  selectionErrors,
  selectionSummary,
  selectionsPayload,
} from './combo-logic';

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

  const onSale = hasSalePrice(product);
  const livePrice = getLivePrice(product);
  const combo = isCombo(product) ? product.combo : null;

  // Combos: each one is its own cart line with its own sizes, name and number (quantity 1).
  const [selections, setSelections] = useState(() => emptySelections(combo));
  const [showComboErrors, setShowComboErrors] = useState(false);
  const comboErrors = combo ? selectionErrors(combo, selections) : {};

  // The combo's jersey number, chosen here in the category the player is shopping in (the active workspace);
  // one chosen in another category is cleared. The cart can still change it and the API checks it again.
  const { selectedWorkspace } = useWorkspace();
  const workspaceId = selectedWorkspace?.id ?? null;
  const { jerseyNumbers, jerseyNumbersLoading, jerseyNumbersError } = useGetJerseyNumbers(
    combo ? workspaceId : null
  );
  const [jerseyChoice, setJerseyChoice] = useState(() => jerseyChoiceFor(null, workspaceId));
  const currentChoice = jerseyChoiceFor(jerseyChoice, workspaceId);
  const jerseyErrorKey = combo ? jerseyNumberError(currentChoice.number, jerseyNumbers) : null;
  const jersey = combo && {
    number: currentChoice.number,
    board: jerseyNumbers,
    loading: jerseyNumbersLoading,
    error: jerseyNumbersError,
    workspaceName: selectedWorkspace?.name,
    errorKey: jerseyErrorKey,
    onChange: (number) =>
      setJerseyChoice(chooseJerseyNumber(currentChoice, jerseyNumbers, number, workspaceId)),
  };

  const existProduct = !!items?.length && items.map((item) => item.id).includes(id);

  const inCart = (items || []).filter((item) => item.id === id);
  const isMaxQuantity = combo
    ? inCart.length >= available
    : !!inCart.length && inCart[0].quantity >= available;

  const defaultValues = {
    id,
    sku,
    name,
    coverUrl,
    available,
    price: livePrice, // live (discounted) price, display only: the server recomputes totals
    originalPrice: onSale ? price : undefined, // shows the discount in the cart / order summary
    colors: colors[0] ?? '',
    size: sizes[0] ?? '',
    quantity: available < 1 ? 0 : 1,
  };

  const methods = useForm({ defaultValues });

  const { reset, watch, setValue, handleSubmit } = methods;

  const values = watch();

  useEffect(() => {
    if (product) {
      reset(defaultValues);
      setSelections(emptySelections(isCombo(product) ? product.combo : null));
      setJerseyChoice(jerseyChoiceFor(null, workspaceId));
      setShowComboErrors(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [product]);

  // Combo line for the cart, or null when something is missing (errors are then shown).
  const buildComboLine = (data) => {
    if (Object.keys(comboErrors).length || jerseyErrorKey) {
      setShowComboErrors(true);
      toast.error(t(Object.keys(comboErrors).length ? 'label_combo_fill_all' : jerseyErrorKey));
      return null;
    }
    const payload = selectionsPayload(combo, selections);
    return withJerseyNumber(
      {
        ...data,
        quantity: 1,
        colors: [],
        size: '',
        subtotal: data.price,
        lineId: comboLineId(id, payload, currentChoice.number),
        comboSelections: payload,
        comboSummary: selectionSummary(combo, payload),
      },
      currentChoice
    );
  };

  const onSubmit = handleSubmit(async (data) => {
    if (combo) {
      const line = buildComboLine(data);
      if (!line) return;
      if (!(items || []).some((item) => item.lineId === line.lineId)) onAddCart?.(line);
      onGotoStep?.(0);
      router.push(paths.dashboard.shop.checkout);
      return;
    }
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
    if (combo) {
      const line = buildComboLine(values);
      if (!line) return;
      if ((items || []).some((item) => item.lineId === line.lineId)) {
        toast.info(t('label_combo_already_in_cart'));
        return;
      }
      onAddCart?.(line);
      toast.success(t('label_combo_added'));
      setSelections(emptySelections(combo));
      setJerseyChoice(jerseyChoiceFor(null, workspaceId));
      setShowComboErrors(false);
      return;
    }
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
  }, [onAddCart, values, combo, selections, comboErrors, items, jerseyChoice, jerseyNumbers, workspaceId]);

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

        {showsStock(available) && (
          <Typography variant="caption" component="div" sx={{ textAlign: 'right' }}>
            {t('label_available')}: {available}
          </Typography>
        )}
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

          {renderPrice}

          {renderSubDescription}
        </Stack>

        {combo && <ComboIncludes combo={combo} size="medium" />}

        <Divider sx={{ borderStyle: 'dashed' }} />

        {combo && (
          <ProductComboForm
            combo={combo}
            selections={selections}
            onChange={setSelections}
            errors={comboErrors}
            showErrors={showComboErrors}
            jersey={jersey}
          />
        )}

        {!combo && renderColorOptions}

        {!combo && renderSizeOptions}

        {!combo && renderQuantity}

        <Divider sx={{ borderStyle: 'dashed' }} />

        {renderActions}
      </Stack>
    </Form>
  );
}
