import dayjs from 'dayjs';

import { DatePicker } from '@mui/x-date-pickers/DatePicker';

// ----------------------------------------------------------------------

const toDay = (value) => value && dayjs(value);

// A date picker that speaks 'YYYY-MM-DD'. Only answers dates that exist and are in the limits.
export function DayField({ label, value, min, max, disabled, onChange, sx }) {
  return (
    <DatePicker
      label={label}
      value={toDay(value) || null}
      minDate={toDay(min) || undefined}
      maxDate={toDay(max) || undefined}
      disabled={disabled}
      onChange={(next, { validationError }) => {
        if (next?.isValid() && !validationError) onChange(next.format('YYYY-MM-DD'));
      }}
      slotProps={{ textField: { size: 'small', sx } }}
    />
  );
}
