import dayjs from 'dayjs';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Switch from '@mui/material/Switch';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import Autocomplete from '@mui/material/Autocomplete';
import FormControlLabel from '@mui/material/FormControlLabel';
import { MobileDatePicker } from '@mui/x-date-pickers/MobileDatePicker';

import { Iconify } from 'src/components/iconify';

import {
  DEFAULT_SIZES,
  newEditorItem,
  MAX_COMBO_ITEMS,
  COMBO_ITEM_TYPES,
  MAX_INSTALLMENTS,
} from './combo-logic';

// ----------------------------------------------------------------------
// Editor del combo (formulario de producto, solo admin). Controlado: `value` = estado del editor de
// combo-logic.js (comboToEditor / editorToCombo), `onChange(next)`.

function OptionsInput({ label, value, onChange, suggestions, helperText }) {
  return (
    <Autocomplete
      multiple
      freeSolo
      size="small"
      options={suggestions}
      value={value}
      onChange={(event, next) =>
        onChange(next.map((v) => String(v).trim()).filter((v, i, a) => v && a.indexOf(v) === i))
      }
      renderTags={(selected, getTagProps) =>
        selected.map((option, index) => (
          <Chip
            {...getTagProps({ index })}
            key={option}
            label={option}
            size="small"
            variant="soft"
          />
        ))
      }
      renderInput={(params) => <TextField {...params} label={label} helperText={helperText} />}
    />
  );
}

export function ProductComboEditor({ value, onChange }) {
  const { t } = useTranslation();
  const items = value?.items || [];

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

  return (
    <Stack spacing={2.5}>
      <Typography variant="body2" sx={{ color: 'text.secondary' }}>
        {t('label_combo_editor_help')}
      </Typography>

      {items.map((item, index) => (
        <Card
          key={item.localId}
          sx={{
            p: 2,
            boxShadow: 'none',
            border: (theme) => `1px solid ${theme.palette.divider}`,
          }}
        >
          <Stack spacing={2}>
            <Stack direction="row" spacing={1} alignItems="flex-start">
              <Stack spacing={2} sx={{ flex: 1, minWidth: 0 }}>
                <TextField
                  size="small"
                  label={t('label_combo_item_name')}
                  placeholder={t('label_combo_item_name_placeholder')}
                  value={item.name}
                  onChange={(event) => updateItem(item.localId, { name: event.target.value })}
                  inputProps={{ maxLength: 80 }}
                />
                {item.type !== 'custom' && (
                  <TextField
                    select
                    size="small"
                    label={t('label_combo_item_type')}
                    value={item.type}
                    onChange={(event) =>
                      updateItem(item.localId, {
                        type: event.target.value,
                        ...(event.target.value === 'choice' && !(item.choices || []).length
                          ? { choices: ['Chaqueta', 'Saco'] }
                          : {}),
                      })
                    }
                    helperText={t(`label_combo_type_${item.type}_help`)}
                  >
                    {COMBO_ITEM_TYPES.map((type) => (
                      <MenuItem key={type} value={type}>
                        {t(`label_combo_type_${type}`)}
                      </MenuItem>
                    ))}
                  </TextField>
                )}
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

            {item.type === 'choice' && (
              <OptionsInput
                label={t('label_combo_choices')}
                helperText={t('label_combo_choices_help')}
                value={item.choices || []}
                suggestions={['Chaqueta', 'Saco']}
                onChange={(choices) => updateItem(item.localId, { choices })}
              />
            )}

            {['garment', 'choice', 'uniform'].includes(item.type) && (
              <OptionsInput
                label={t('label_combo_sizes')}
                helperText={t('label_combo_sizes_help')}
                value={item.sizes || []}
                suggestions={[...DEFAULT_SIZES, 'Única']}
                onChange={(sizes) => updateItem(item.localId, { sizes })}
              />
            )}

            {item.type === 'uniform' && (
              <Box display="grid" gap={2} gridTemplateColumns={{ xs: '1fr', sm: 'repeat(3, 1fr)' }}>
                <TextField
                  size="small"
                  type="number"
                  label={t('label_combo_name_max_length')}
                  value={item.nameMaxLength}
                  onChange={(event) =>
                    updateItem(item.localId, { nameMaxLength: Number(event.target.value) })
                  }
                />
                <TextField
                  size="small"
                  type="number"
                  label={t('label_combo_number_min')}
                  value={item.numberMin}
                  onChange={(event) =>
                    updateItem(item.localId, { numberMin: Number(event.target.value) })
                  }
                />
                <TextField
                  size="small"
                  type="number"
                  label={t('label_combo_number_max')}
                  value={item.numberMax}
                  onChange={(event) =>
                    updateItem(item.localId, { numberMax: Number(event.target.value) })
                  }
                />
              </Box>
            )}

            {item.type === 'custom' && (
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                {t('label_combo_type_custom_help', {
                  fields: (item.fields || []).map((f) => f.label).join(', '),
                })}
              </Typography>
            )}
          </Stack>
        </Card>
      ))}

      <Box>
        <Button
          size="small"
          variant="soft"
          startIcon={<Iconify icon="mingcute:add-line" />}
          disabled={items.length >= MAX_COMBO_ITEMS}
          onClick={() => setItems([...items, newEditorItem('garment')])}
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
