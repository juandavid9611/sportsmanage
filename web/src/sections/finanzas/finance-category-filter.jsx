import { useTranslation } from 'react-i18next';

import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';

import { ALL_CATEGORIES } from './club-finance';

// ----------------------------------------------------------------------
// Filtro "Categoría: Todas / <cada categoría del club>" de Egresos, Presupuesto y Resumen. Por
// defecto "Todas": las finanzas son del club, la categoría es solo una etiqueta (2026-11-18).

export function FinanceCategoryFilter({ value, onChange, categories, size = 'small', sx }) {
  const { t } = useTranslation();

  return (
    <TextField
      select
      size={size}
      label={t('label_finance_category')}
      value={value || ALL_CATEGORIES}
      onChange={(event) => onChange(event.target.value)}
      sx={{ minWidth: 180, ...sx }}
    >
      <MenuItem value={ALL_CATEGORIES}>{t('label_finance_all_categories')}</MenuItem>
      {categories.map((category) => (
        <MenuItem key={category.id} value={category.id}>
          {category.name}
        </MenuItem>
      ))}
    </TextField>
  );
}
