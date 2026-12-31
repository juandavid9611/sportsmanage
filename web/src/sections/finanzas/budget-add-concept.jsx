import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import Autocomplete from '@mui/material/Autocomplete';
import InputAdornment from '@mui/material/InputAdornment';

import { fCurrency } from 'src/utils/format-number';

import { Iconify } from 'src/components/iconify';
import { NumberField } from 'src/components/number-input';

import { nameKey } from './budget-logic';

// ----------------------------------------------------------------------
// Agregar un concepto sin salir de la categoría: se escribe uno nuevo o se elige uno que ya existe
// (de otros meses, archivado o un torneo planeado), que llega con su monto.
// options: [{ name, unit_cost, hint }]. onAdd({ name, unit_cost }) -> promesa.

export function BudgetAddConcept({ options, onAdd, autoFocus }) {
  const { t } = useTranslation();
  const [name, setName] = useState('');
  const [amount, setAmount] = useState(0);
  const [saving, setSaving] = useState(false);
  const ready = !!name.trim() && amount > 0;

  const handleName = (value) => {
    setName(value);
    const option = options.find((row) => nameKey(row.name) === nameKey(value));
    if (option) setAmount(option.unit_cost);
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (!ready || saving) return;
    setSaving(true);
    const added = await onAdd({ name: name.trim(), unit_cost: amount });
    setSaving(false);
    if (added) {
      setName('');
      setAmount(0);
    }
  };

  return (
    <Box component="form" onSubmit={handleSubmit} sx={{ pt: 2 }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
        <Autocomplete
          freeSolo
          fullWidth
          size="small"
          inputValue={name}
          options={options}
          getOptionLabel={(option) => (typeof option === 'string' ? option : option.name)}
          onInputChange={(event, value) => handleName(value)}
          renderOption={(props, option) => (
            <Box component="li" {...props} key={option.name}>
              <Box sx={{ flexGrow: 1, minWidth: 0 }}>
                <Typography variant="body2" noWrap>
                  {option.name}
                </Typography>
                {option.hint && (
                  <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                    {option.hint}
                  </Typography>
                )}
              </Box>
              <Typography variant="body2" sx={{ ml: 2, color: 'text.secondary' }}>
                {fCurrency(option.unit_cost)}
              </Typography>
            </Box>
          )}
          renderInput={(params) => (
            <TextField {...params} autoFocus={autoFocus} label={t('label_budget_new_concept')} />
          )}
        />
        <NumberField
          size="small"
          value={amount}
          onChange={setAmount}
          label={t('label_budget_price')}
          InputProps={{ startAdornment: <InputAdornment position="start">$</InputAdornment> }}
          sx={{ width: { xs: 1, sm: 170 }, flexShrink: 0 }}
        />
        <LoadingButton
          type="submit"
          variant="soft"
          color="primary"
          loading={saving}
          disabled={!ready}
          startIcon={<Iconify icon="mingcute:add-line" />}
          sx={{ flexShrink: 0 }}
        >
          {t('label_budget_add')}
        </LoadingButton>
      </Stack>
    </Box>
  );
}
