import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

const ICON = { macro: 'solar:map-bold', meso: 'solar:widget-4-bold' };

// Says which level of the plan comes next: the macrocycle (the whole season) or its mesocycles.
export function LevelHeader({ level, count }) {
  const { t } = useTranslation();
  return (
    <Stack direction="row" spacing={1.5} alignItems="center">
      <Box
        sx={{
          width: 40,
          height: 40,
          flexShrink: 0,
          display: 'flex',
          borderRadius: 1.25,
          alignItems: 'center',
          justifyContent: 'center',
          color: level === 'macro' ? 'background.paper' : 'primary.contrastText',
          bgcolor: level === 'macro' ? 'text.primary' : 'primary.main',
        }}
      >
        <Iconify icon={ICON[level]} width={22} />
      </Box>
      <div>
        <Typography variant="h6">
          {level === 'macro' ? t('season_macrocycle') : t('season_mesocycles_count', { count })}
        </Typography>
        <Typography variant="body2" sx={{ color: 'text.secondary' }}>
          {t(`season_${level}_hint`)}
        </Typography>
      </div>
    </Stack>
  );
}
