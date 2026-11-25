import dayjs from 'dayjs';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Switch from '@mui/material/Switch';
import Avatar from '@mui/material/Avatar';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import Autocomplete from '@mui/material/Autocomplete';
import FormControlLabel from '@mui/material/FormControlLabel';
import { MobileDatePicker } from '@mui/x-date-pickers/MobileDatePicker';

import { Iconify } from 'src/components/iconify';

import {
  newEditorItem,
  suggestItemName,
  MAX_COMBO_ITEMS,
  MAX_INSTALLMENTS,
  componentOptions,
  MAX_PRODUCTS_PER_ITEM,
} from './combo-logic';

// ----------------------------------------------------------------------
// Editor del combo (formulario de producto, solo admin). Cada ítem elige uno o varios productos ya
// creados (varios = quien compra elige uno, p. ej. Chaqueta o saco). Controlado: `value` = estado
// de combo-logic.js (comboToEditor / editorToCombo), `onChange(next)`; `products` = catálogo.

export function ProductComboEditor({ value, onChange, products, productsLoading, selfId }) {
  const { t } = useTranslation();
  const items = value?.items || [];
  const options = componentOptions(products, selfId);
  const byId = Object.fromEntries((products || []).map((p) => [p.id, p]));

  const setItems = (next) => onChange({ ...value, items: next });
  const updateItem = (localId, patch) =>
    setItems(items.map((item) => (item.localId === localId ? { ...item, ...patch } : item)));
  const removeItem = (localId) => setItems(items.filter((item) => item.localId !== localId));
  const moveItem = (index, delta) => {
    const next = [...items];
    const [moved] = next.splice(index, 1);
    next.splice(index + delta, 0, moved);
    setItems(next);
  };

  const describe = (product) => {
    const parts = [];
    if (product.sizes?.length) parts.push(product.sizes.join(', '));
    if (product.personalization) parts.push(t('label_combo_personalized_short'));
    if (product.publish === 'draft') parts.push(t('label_combo_draft_short'));
    return parts.join(' · ');
  };

  return (
    <Stack spacing={2.5}>
      <Typography variant="body2" sx={{ color: 'text.secondary' }}>
        {t('label_combo_editor_help')}
      </Typography>

      {!productsLoading && !options.length && (
        <Alert severity="info">{t('label_combo_no_products')}</Alert>
      )}

      {items.map((item, index) => (
        <Card
          key={item.localId}
          sx={{ p: 2, boxShadow: 'none', border: (theme) => `1px solid ${theme.palette.divider}` }}
        >
          <Stack direction="row" spacing={1} alignItems="flex-start">
            <Stack spacing={2} sx={{ flex: 1, minWidth: 0 }}>
              <Autocomplete
                multiple
                size="small"
                options={options}
                loading={productsLoading}
                value={item.productIds.map((id) => byId[id] || { id, name: id })}
                isOptionEqualToValue={(option, selected) => option.id === selected.id}
                getOptionLabel={(option) => option.name || ''}
                getOptionDisabled={() => item.productIds.length >= MAX_PRODUCTS_PER_ITEM}
                onChange={(event, next) => {
                  const productIds = next.map((p) => p.id);
                  const suggested = suggestItemName(item.productIds, products);
                  // The name follows the products until the admin writes their own.
                  const followName = !item.name.trim() || item.name === suggested;
                  updateItem(item.localId, {
                    productIds,
                    ...(followName ? { name: suggestItemName(productIds, products) } : {}),
                  });
                }}
                renderOption={(props, option) => (
                  <li {...props} key={option.id}>
                    <Avatar
                      src={option.coverUrl}
                      variant="rounded"
                      sx={{ width: 32, height: 32, mr: 1.5 }}
                    />
                    <Box sx={{ minWidth: 0 }}>
                      <Typography variant="body2" noWrap>
                        {option.name}
                      </Typography>
                      <Typography variant="caption" sx={{ color: 'text.secondary' }} noWrap>
                        {describe(option)}
                      </Typography>
                    </Box>
                  </li>
                )}
                renderTags={(selected, getTagProps) =>
                  selected.map((option, i) => (
                    <Chip
                      {...getTagProps({ index: i })}
                      key={option.id}
                      label={option.name}
                      size="small"
                      variant="soft"
                    />
                  ))
                }
                renderInput={(params) => (
                  <TextField
                    {...params}
                    label={t('label_combo_item_products')}
                    helperText={
                      item.productIds.length > 1
                        ? t('label_combo_item_choice_help')
                        : t('label_combo_item_products_help')
                    }
                  />
                )}
              />
              <TextField
                size="small"
                label={t('label_combo_item_name')}
                placeholder={t('label_combo_item_name_placeholder')}
                value={item.name}
                onChange={(event) => updateItem(item.localId, { name: event.target.value })}
                inputProps={{ maxLength: 80 }}
              />
            </Stack>
            <Stack>
              <Tooltip title={t('label_combo_move_up')}>
                <span>
                  <IconButton
                    size="small"
                    disabled={index === 0}
                    onClick={() => moveItem(index, -1)}
                  >
                    <Iconify icon="eva:arrow-ios-upward-fill" width={18} />
                  </IconButton>
                </span>
              </Tooltip>
              <Tooltip title={t('label_combo_move_down')}>
                <span>
                  <IconButton
                    size="small"
                    disabled={index === items.length - 1}
                    onClick={() => moveItem(index, 1)}
                  >
                    <Iconify icon="eva:arrow-ios-downward-fill" width={18} />
                  </IconButton>
                </span>
              </Tooltip>
              <Tooltip title={t('label_combo_remove_item')}>
                <IconButton
                  size="small"
                  onClick={() => removeItem(item.localId)}
                  sx={{ '&:hover': { color: 'error.main' } }}
                >
                  <Iconify icon="solar:trash-bin-trash-bold" width={18} />
                </IconButton>
              </Tooltip>
            </Stack>
          </Stack>
        </Card>
      ))}

      <Box>
        <Button
          size="small"
          variant="soft"
          startIcon={<Iconify icon="mingcute:add-line" />}
          disabled={items.length >= MAX_COMBO_ITEMS}
          onClick={() => setItems([...items, newEditorItem()])}
        >
          {t('label_combo_add_item')}
        </Button>
      </Box>

      <Divider sx={{ borderStyle: 'dashed' }} />

      <Stack spacing={2}>
        <FormControlLabel
          control={
            <Switch
              checked={!!value?.allowInstallments}
              onChange={(event) => onChange({ ...value, allowInstallments: event.target.checked })}
            />
          }
          label={t('label_combo_allow_installments')}
        />
        {value?.allowInstallments && (
          <TextField
            size="small"
            type="number"
            label={t('label_combo_max_installments')}
            helperText={t('label_combo_max_installments_help', { max: MAX_INSTALLMENTS })}
            value={value.maxInstallments}
            onChange={(event) =>
              onChange({ ...value, maxInstallments: Number(event.target.value) })
            }
            sx={{ maxWidth: 280 }}
          />
        )}
        <MobileDatePicker
          label={t('label_combo_payment_due_date')}
          value={value?.paymentDueDate ? dayjs(value.paymentDueDate) : null}
          onChange={(next) =>
            onChange({
              ...value,
              paymentDueDate: next && next.isValid() ? next.format('YYYY-MM-DD') : '',
            })
          }
          format="DD/MM/YYYY"
          slotProps={{
            textField: {
              size: 'small',
              helperText: t('label_combo_payment_due_date_help'),
              sx: { maxWidth: 280 },
            },
            actionBar: { actions: ['clear', 'cancel', 'accept'] },
          }}
        />
      </Stack>
    </Stack>
  );
}
