import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';

import { Iconify } from 'src/components/iconify';

import { ZONE_STYLE_OPTIONS } from './config';
import { HsvColorPicker } from '../hsv-color-picker';

// ----------------------------------------------------------------------

// How a zone looks: { color, style }. The same for the next one to draw and for those already drawn.
export function ZoneFields({ look, onChange }) {
  const { t } = useTranslation();
  return (
    <Stack direction="row" spacing={1} alignItems="center">
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {t('label_color')}
      </Typography>
      <HsvColorPicker value={look.color} onChange={(color) => onChange({ color })} />
      <ToggleButtonGroup
        exclusive
        size="small"
        value={look.style || 'solid'}
        onChange={(_, style) => style && onChange({ style })}
      >
        {ZONE_STYLE_OPTIONS.map((option) => (
          <ToggleButton key={option.value} value={option.value} aria-label={t(option.labelKey)}>
            <Tooltip title={t(option.labelKey)}>
              <Box component="span" display="flex">
                <Iconify icon={option.icon} />
              </Box>
            </Tooltip>
          </ToggleButton>
        ))}
      </ToggleButtonGroup>
    </Stack>
  );
}
