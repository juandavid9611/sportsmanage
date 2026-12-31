import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Tooltip from '@mui/material/Tooltip';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';

import { Iconify } from 'src/components/iconify';

import { ARROW_MAP, ARROW_WIDTHS } from './config';
import { HsvColorPicker } from '../hsv-color-picker';

// ----------------------------------------------------------------------

export function ArrowFields({ arrow, onChange, onStraighten }) {
  const { t } = useTranslation();
  const config = ARROW_MAP[arrow.type];

  return (
    <Stack direction="row" useFlexGap spacing={1} alignItems="center" sx={{ flexWrap: 'wrap' }}>
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {t('label_color')}
      </Typography>
      <HsvColorPicker value={arrow.color || config.color} onChange={(color) => onChange({ color })} />
      {arrow.color && (
        <Tooltip title={t('board_line_color_reset')}>
          <IconButton size="small" onClick={() => onChange({ color: null })}>
            <Iconify icon="solar:close-circle-bold" />
          </IconButton>
        </Tooltip>
      )}
      {arrow.type !== 'measure' && (
        <>
          <ToggleButtonGroup
            exclusive
            size="small"
            aria-label={t('board_width_line')}
            value={arrow.width || config.width || 2.5}
            onChange={(_, width) => width && onChange({ width })}
          >
            {ARROW_WIDTHS.map((width) => (
              <ToggleButton key={width} value={width}>
                <Box sx={{ width: 18, height: 18, display: 'flex', alignItems: 'center' }}>
                  <Box sx={{ width: 1, height: width * 1.2, bgcolor: 'currentColor', borderRadius: 1 }} />
                </Box>
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
          <TextField
            size="small"
            label={t('board_number')}
            value={arrow.number || ''}
            onChange={(event) => onChange({ number: event.target.value.replace(/\D/g, '').slice(0, 2) })}
            inputProps={{ inputMode: 'numeric' }}
            sx={{ width: 70 }}
          />
        </>
      )}
      {typeof arrow.cx === 'number' && (
        <Button size="small" variant="soft" color="inherit" onClick={onStraighten}>
          {t('board_straighten')}
        </Button>
      )}
    </Stack>
  );
}
