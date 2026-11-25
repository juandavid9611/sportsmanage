import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';

import { fillableItems } from './combo-logic';

// ----------------------------------------------------------------------
// Qué incluye el combo (chips, como en el afiche de la pretemporada).

export function ComboIncludes({ combo, size = 'small' }) {
  return (
    <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 0.75 }}>
      {(combo?.items || []).map((item) => (
        <Chip key={item.key} label={item.name} size={size} color="primary" variant="soft" />
      ))}
    </Stack>
  );
}

// ----------------------------------------------------------------------
// Lo que llena quien compra, por ítem del combo (tallas, chaqueta o saco, nombre y número).
// Controlado: `selections` {itemKey: {fieldKey: value}}, `errors` {`item.field`: llave i18n} (de
// selectionErrors), visibles solo cuando `showErrors`.

export function ProductComboForm({ combo, selections, onChange, errors = {}, showErrors = false }) {
  const { t } = useTranslation();

  const setValue = (itemKey, fieldKey, value) =>
    onChange({
      ...selections,
      [itemKey]: { ...(selections?.[itemKey] || {}), [fieldKey]: value },
    });

  return (
    <Stack spacing={2.5}>
      {fillableItems(combo).map((item) => (
        <Box key={item.key}>
          <Typography variant="subtitle2" sx={{ mb: 1.5 }}>
            {item.name}
          </Typography>
          <Box display="grid" gap={1.5} gridTemplateColumns={{ xs: '1fr', sm: 'repeat(2, 1fr)' }}>
            {item.fields.map((field) => {
              const id = `${item.key}.${field.key}`;
              const error = showErrors && errors[id];
              const value = selections?.[item.key]?.[field.key] ?? '';
              const common = {
                size: 'small',
                fullWidth: true,
                label: field.label,
                value,
                error: !!error,
                helperText: error ? t(error, field) : undefined,
                onChange: (event) => setValue(item.key, field.key, event.target.value),
              };
              if (field.type === 'size' || field.type === 'choice') {
                return (
                  <TextField key={field.key} select {...common}>
                    {field.options.map((option) => (
                      <MenuItem key={option} value={option}>
                        {option}
                      </MenuItem>
                    ))}
                  </TextField>
                );
              }
              if (field.type === 'number') {
                return (
                  <TextField
                    key={field.key}
                    type="number"
                    inputProps={{ min: field.min, max: field.max, step: 1 }}
                    {...common}
                    helperText={error ? t(error, field) : t('label_combo_number_hint', field)}
                  />
                );
              }
              return (
                <TextField
                  key={field.key}
                  inputProps={{ maxLength: field.maxLength }}
                  {...common}
                  helperText={
                    error
                      ? t(error, field)
                      : t('label_combo_text_hint', {
                          count: String(value).length,
                          max: field.maxLength,
                        })
                  }
                />
              );
            })}
          </Box>
        </Box>
      ))}
    </Stack>
  );
}

// ----------------------------------------------------------------------
// Resumen de lo elegido (carrito y detalle de la orden): "Uniforme: Talla camiseta M · Número 10".

export function ComboSelectionsSummary({ summary }) {
  return (
    <Stack spacing={0.25}>
      {(summary || [])
        .filter((item) => item.values.length)
        .map((item) => (
          <Typography key={item.itemName} variant="caption" sx={{ color: 'text.secondary' }}>
            <Box component="span" sx={{ fontWeight: 'fontWeightSemiBold', color: 'text.primary' }}>
              {item.itemName}:
            </Box>{' '}
            {item.values.map((v) => `${v.label} ${v.value}`).join(' · ')}
          </Typography>
        ))}
    </Stack>
  );
}
