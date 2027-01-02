import { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Popover from '@mui/material/Popover';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';

import { Iconify } from 'src/components/iconify';

import {
  AREAS,
  FORMATS,
  DIVISIONS,
  SIZE_LIMITS,
  GRID_LIMITS,
  ORIENTATIONS,
  PITCH_STYLES,
  DEFAULT_PITCH,
} from './pitches';

// ----------------------------------------------------------------------

// Keeps what is being typed and only answers with numbers inside the limits.
function NumberField({ label, value, limits, onChange }) {
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  const valid = text !== '' && Number(text) >= limits.min && Number(text) <= limits.max;

  return (
    <TextField
      size="small"
      type="number"
      label={label}
      value={text}
      error={!valid}
      onChange={(event) => {
        setText(event.target.value);
        const next = Number(event.target.value);
        if (event.target.value !== '' && next >= limits.min && next <= limits.max) onChange(next);
      }}
      onBlur={() => !valid && setText(String(value))}
      inputProps={{ ...limits, inputMode: 'decimal' }}
      sx={{ flex: 1 }}
    />
  );
}

// `pitch` is null while the drawing keeps the old pitch: the first change moves it to a measured one.
export function PitchSettings({ pitch, onChange }) {
  const { t } = useTranslation();
  const [anchor, setAnchor] = useState(null);
  const current = pitch || { ...DEFAULT_PITCH, area: 'full' };
  const change = (patch) => onChange({ ...current, ...patch });

  const select = (name, label, options, prefix) => (
    <TextField
      select
      fullWidth
      size="small"
      label={t(label)}
      value={current[name]}
      onChange={(event) => change({ [name]: event.target.value })}
    >
      {options.map((option) => (
        <MenuItem key={option} value={option}>
          {t(`${prefix}_${option}`)}
        </MenuItem>
      ))}
    </TextField>
  );

  const toggle = (name, options, prefix) => (
    <ToggleButtonGroup
      exclusive
      fullWidth
      size="small"
      value={current[name]}
      onChange={(_, next) => next && change({ [name]: next })}
    >
      {options.map((option) => (
        <ToggleButton key={option} value={option}>
          {t(`${prefix}_${option}`)}
        </ToggleButton>
      ))}
    </ToggleButtonGroup>
  );

  return (
    <>
      <Button
        size="small"
        variant="soft"
        color="inherit"
        startIcon={<Iconify icon="mdi:soccer-field" />}
        onClick={(event) => setAnchor(event.currentTarget)}
      >
        {pitch ? t(`board_area_${pitch.area}`) : t('board_pitch')}
      </Button>

      <Popover
        open={!!anchor}
        anchorEl={anchor}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}
      >
        <Stack spacing={2} sx={{ p: 2, width: 320, maxWidth: 1 }}>
          {!pitch && (
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {t('board_pitch_old')}
            </Typography>
          )}
          {select('area', 'board_area', AREAS, 'board_area')}
          {current.area !== 'free' && (
            <TextField
              select
              fullWidth
              size="small"
              label={t('board_format')}
              value={current.format}
              onChange={(event) => {
                const { length, width } = FORMATS[event.target.value];
                change({ format: event.target.value, length, width });
              }}
            >
              {Object.keys(FORMATS).map((format) => (
                <MenuItem key={format} value={format}>
                  {t(`board_format_${format}`)}
                </MenuItem>
              ))}
            </TextField>
          )}
          <Stack direction="row" spacing={1.5}>
            <NumberField
              label={t('board_length')}
              value={current.length}
              limits={SIZE_LIMITS}
              onChange={(length) => change({ length })}
            />
            <NumberField
              label={t('board_width')}
              value={current.width}
              limits={SIZE_LIMITS}
              onChange={(width) => change({ width })}
            />
          </Stack>
          {toggle('orientation', ORIENTATIONS, 'board_orientation')}
          {toggle('style', PITCH_STYLES, 'board_style')}
          {select('division', 'board_division', DIVISIONS, 'board_division')}
          {current.division === 'grid' && (
            <Stack direction="row" spacing={1.5}>
              <NumberField
                label={t('board_grid_cols')}
                value={current.cols}
                limits={GRID_LIMITS}
                onChange={(cols) => change({ cols: Math.round(cols) })}
              />
              <NumberField
                label={t('board_grid_rows')}
                value={current.rows}
                limits={GRID_LIMITS}
                onChange={(rows) => change({ rows: Math.round(rows) })}
              />
            </Stack>
          )}
        </Stack>
      </Popover>
    </>
  );
}
