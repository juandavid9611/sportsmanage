import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Avatar from '@mui/material/Avatar';
import { alpha } from '@mui/material/styles';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';

import { Iconify } from 'src/components/iconify';

import { JerseyNumberPicker } from './jersey-number-picker';
import { itemProduct, chooseProduct, itemNeedsInput, PRINT_NAME_MAX } from './combo-logic';

// ----------------------------------------------------------------------
// Qué incluye el combo (chips, como en el afiche de la pretemporada).

// One light-blue block per item, one below the other, with the full name (long names wrap).
export function ComboIncludes({ combo, size = 'small' }) {
  return (
    <Stack spacing={0.75} sx={{ width: 1 }}>
      {(combo?.items || []).map((item) => (
        <Stack
          key={item.key}
          direction="row"
          alignItems="center"
          spacing={1}
          sx={{
            px: 1.25,
            py: size === 'small' ? 0.5 : 0.75,
            borderRadius: 1,
            color: 'primary.dark',
            bgcolor: (theme) => alpha(theme.palette.primary.main, 0.08),
            typography: size === 'small' ? 'caption' : 'body2',
            fontWeight: 'fontWeightSemiBold',
          }}
        >
          <Iconify
            icon="eva:checkmark-fill"
            width={size === 'small' ? 14 : 16}
            sx={{ flexShrink: 0 }}
          />
          <Box component="span" sx={{ minWidth: 0, overflowWrap: 'anywhere' }}>
            {item.name}
          </Box>
        </Stack>
      ))}
    </Stack>
  );
}

// ----------------------------------------------------------------------
// Lo que elige quien compra, por ítem del combo: el producto (si hay varios, p. ej. chaqueta o saco),
// su talla, y el nombre si el producto lo lleva (uniforme; su número es el de camiseta del combo, elegido aquí).
// Controlado: `selections` {itemKey: {productId, size, color, name}}, `errors` {`item.campo`: llave i18n} de
// selectionErrors,
// visibles solo cuando `showErrors`.

//
// `jersey` = { number, board, loading, error, workspaceName, onChange, errorKey }: the combo's shirt number (one
// per combo, required). It sits next to the uniform's name (the personalized product); a combo without one shows
// it in its own block.
export function ProductComboForm({
  combo,
  selections,
  onChange,
  errors = {},
  showErrors = false,
  jersey,
}) {
  const { t } = useTranslation();

  const setField = (itemKey, field, value) =>
    onChange({ ...selections, [itemKey]: { ...(selections?.[itemKey] || {}), [field]: value } });
  const errorOf = (itemKey, field) => showErrors && errors[`${itemKey}.${field}`];
  const message = (key) => t(key, { max: PRINT_NAME_MAX });

  const jerseyItemKey = (combo?.items || []).find(
    (item) => itemNeedsInput(item) && itemProduct(item, selections?.[item.key])?.personalization
  )?.key;
  // `withCaption`: next to the uniform the field needs its label; the standalone block has its own title.
  const renderJersey = (withCaption) => (
    <Stack spacing={0.75}>
      {withCaption && (
        <Typography variant="caption" sx={{ color: 'text.secondary' }}>
          {t('label_jersey_number')}
        </Typography>
      )}
      <JerseyNumberPicker
        value={jersey.number}
        blocked={jersey.errorKey === 'label_jersey_number_unavailable'}
        errorText={
          showErrors && jersey.errorKey === 'label_combo_jersey_required' ? t(jersey.errorKey) : null
        }
        board={jersey.board}
        loading={jersey.loading}
        error={jersey.error}
        workspaceName={jersey.workspaceName}
        noWorkspace={jersey.noWorkspace}
        onChange={jersey.onChange}
      />
    </Stack>
  );

  return (
    <Stack spacing={2.5}>
      {(combo?.items || []).filter(itemNeedsInput).map((item) => {
        const sel = selections?.[item.key] || {};
        const product = itemProduct(item, sel);
        const products = item.products || [];
        return (
          <Box key={item.key}>
            <Typography variant="subtitle2" sx={{ mb: 1.5 }}>
              {item.name}
            </Typography>
            <Box display="grid" gap={1.5} gridTemplateColumns={{ xs: '1fr', sm: 'repeat(2, 1fr)' }}>
              {products.length > 1 && (
                <TextField
                  select
                  size="small"
                  fullWidth
                  label={t('label_combo_field_product')}
                  value={sel.productId || ''}
                  error={!!errorOf(item.key, 'product')}
                  helperText={errorOf(item.key, 'product') && message(errorOf(item.key, 'product'))}
                  onChange={(event) =>
                    onChange(chooseProduct(selections, item, event.target.value))
                  }
                >
                  {products.map((p) => (
                    <MenuItem key={p.id} value={p.id}>
                      <Stack direction="row" spacing={1} alignItems="center">
                        <Avatar src={p.coverUrl} variant="rounded" sx={{ width: 24, height: 24 }} />
                        <span>{p.name}</span>
                      </Stack>
                    </MenuItem>
                  ))}
                </TextField>
              )}

              {!!product?.sizes?.length && (
                <TextField
                  select
                  size="small"
                  fullWidth
                  label={
                    products.length > 1
                      ? `${t('label_combo_field_size')} – ${product.name}`
                      : t('label_combo_field_size')
                  }
                  value={sel.size || ''}
                  error={!!errorOf(item.key, 'size')}
                  helperText={errorOf(item.key, 'size') && message(errorOf(item.key, 'size'))}
                  onChange={(event) => setField(item.key, 'size', event.target.value)}
                >
                  {product.sizes.map((size) => (
                    <MenuItem key={size} value={size}>
                      {size}
                    </MenuItem>
                  ))}
                </TextField>
              )}

              {!!product?.colors?.length && (
                <TextField
                  select
                  size="small"
                  fullWidth
                  label={t('label_combo_field_sleeve')}
                  value={sel.color || ''}
                  error={!!errorOf(item.key, 'color')}
                  helperText={errorOf(item.key, 'color') && message(errorOf(item.key, 'color'))}
                  onChange={(event) => setField(item.key, 'color', event.target.value)}
                >
                  {product.colors.map((color) => (
                    <MenuItem key={color} value={color}>
                      {color}
                    </MenuItem>
                  ))}
                </TextField>
              )}

              {product?.personalization && (
                <>
                  <TextField
                    size="small"
                    fullWidth
                    label={t('label_combo_field_name')}
                    value={sel.name || ''}
                    inputProps={{ maxLength: PRINT_NAME_MAX }}
                    error={!!errorOf(item.key, 'name')}
                    helperText={
                      errorOf(item.key, 'name')
                        ? message(errorOf(item.key, 'name'))
                        : t('label_combo_text_hint', {
                            count: String(sel.name || '').length,
                            max: PRINT_NAME_MAX,
                          })
                    }
                    onChange={(event) => setField(item.key, 'name', event.target.value)}
                  />
                  {/* The printed number is the combo's jersey number. */}
                  {jersey && item.key === jerseyItemKey && renderJersey(true)}
                </>
              )}
            </Box>
          </Box>
        );
      })}

      {jersey && !jerseyItemKey && (
        <Box>
          <Typography variant="subtitle2" sx={{ mb: 1.5 }}>
            {t('label_jersey_number')}
          </Typography>
          {renderJersey(false)}
        </Box>
      )}
    </Stack>
  );
}

// ----------------------------------------------------------------------
// Resumen de lo elegido (carrito y órdenes): "Chaqueta o saco: Prenda Saco · Talla L".

// `jerseyNumber` (a combo line's shirt number) goes first; when it is given (even null: not chosen yet) the
// uniform's own number is not repeated.
export function ComboSelectionsSummary({ summary, jerseyNumber }) {
  const { t } = useTranslation();
  const label = (v) => (v.fieldKey ? t(`label_combo_field_${v.fieldKey}`) : v.label);
  const withJersey = jerseyNumber !== undefined;
  return (
    <Stack component="span" spacing={0.25} sx={{ display: 'flex' }}>
      {withJersey && jerseyNumber !== null && (
        <Typography
          component="span"
          variant="caption"
          sx={{ fontWeight: 'fontWeightSemiBold', color: 'text.primary' }}
        >
          {t('label_jersey_number_chosen', { number: jerseyNumber })}
        </Typography>
      )}
      {(summary || [])
        .map((item) =>
          withJersey ? { ...item, values: item.values.filter((v) => v.fieldKey !== 'number') } : item
        )
        .filter((item) => item.values.length)
        .map((item) => (
          <Typography
            key={item.itemName}
            component="span"
            variant="caption"
            sx={{ color: 'text.secondary' }}
          >
            <Box component="span" sx={{ fontWeight: 'fontWeightSemiBold', color: 'text.primary' }}>
              {item.itemName}:
            </Box>{' '}
            {item.values.map((v) => `${label(v)} ${v.value}`).join(' · ')}
          </Typography>
        ))}
    </Stack>
  );
}
