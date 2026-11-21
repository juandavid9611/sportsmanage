import { useRef, useState, useCallback } from 'react';

import TextField from '@mui/material/TextField';

// ----------------------------------------------------------------------
// A plain (non-currency-symbol) integer TextField that shows thousand
// separators as you type — ej. "525.000" instead of "525000". It formats with
// 'es-CO' (the app's currency is COP) and not with the app's number locale
// ('es-ES'), because es-ES does not group 4-digit numbers ("5000") and es-CO
// does ("5.000"). No external masking library:
// each keystroke strips everything but digits (and a leading "-" when
// allowNegative), reformats, and restores the cursor by counting kept
// characters instead of raw offsets, so grouping dots appearing/disappearing
// mid-type doesn't throw the cursor to the end.

function isKeptChar(ch) {
  return /[\d-]/.test(ch);
}

function parseValue(raw, allowNegative) {
  const trimmed = (raw || '').trim();
  const isNegative = allowNegative && trimmed.startsWith('-');
  const digits = trimmed.replace(/[^\d]/g, '');
  const numeric = digits ? Number(digits) : 0;
  return isNegative ? -numeric : numeric;
}

const NUMBER_FORMAT = new Intl.NumberFormat('es-CO', { maximumFractionDigits: 0 });

function formatValue(value) {
  if (value === '' || value === null || value === undefined || Number.isNaN(value)) return '';
  const num = Number(value);
  const formatted = NUMBER_FORMAT.format(Math.abs(num));
  return num < 0 ? `-${formatted}` : formatted;
}

export function NumberField({ value, onChange, allowNegative = false, onFocus, inputRef, ...other }) {
  const localRef = useRef(null);
  // A lone "-" has no numeric value, so the field remembers it to keep showing it while the user
  // types the digits that follow (only when the field accepts negatives).
  const [minusOnly, setMinusOnly] = useState(false);
  const setRef = useCallback(
    (el) => {
      localRef.current = el;
      if (typeof inputRef === 'function') inputRef(el);
      else if (inputRef) inputRef.current = el;
    },
    [inputRef]
  );

  const handleChange = useCallback(
    (event) => {
      const input = event.target;
      const prevCursor = input.selectionStart ?? input.value.length;
      const keptBeforeCursor = [...input.value.slice(0, prevCursor)].filter(isKeptChar).length;

      const numericValue = parseValue(input.value, allowNegative);
      const isMinusOnly = allowNegative && input.value.trim() === '-';
      const formatted = isMinusOnly ? '-' : formatValue(numericValue);
      setMinusOnly(isMinusOnly);

      onChange(numericValue || 0); // never -0

      requestAnimationFrame(() => {
        if (!localRef.current) return;
        let seen = 0;
        let pos = formatted.length;
        for (let i = 0; i < formatted.length; i += 1) {
          if (isKeptChar(formatted[i])) seen += 1;
          if (seen === keptBeforeCursor) {
            pos = i + 1;
            break;
          }
        }
        if (keptBeforeCursor === 0) pos = 0;
        localRef.current.setSelectionRange(pos, pos);
      });
    },
    [onChange, allowNegative]
  );

  return (
    <TextField
      {...other}
      inputRef={setRef}
      value={minusOnly && !value ? '-' : formatValue(value)}
      onChange={handleChange}
      onBlur={(event) => {
        setMinusOnly(false);
        other.onBlur?.(event);
      }}
      onFocus={(event) => {
        event.target.select();
        onFocus?.(event);
      }}
      inputProps={{ inputMode: 'numeric', autoComplete: 'off', ...other.inputProps }}
    />
  );
}
