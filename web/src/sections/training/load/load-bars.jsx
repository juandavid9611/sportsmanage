import { useRef, useEffect } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';

// ----------------------------------------------------------------------

const COLOR = { planned: 'grey.400', real: 'primary.main' };
const SERIES = ['planned', 'real'];

export function LoadLegend() {
  const { t } = useTranslation();
  return SERIES.map((name) => (
    <Stack key={name} direction="row" alignItems="center" spacing={0.75}>
      <Box sx={{ width: 10, height: 10, borderRadius: 0.5, bgcolor: COLOR[name] }} />
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {t(`training_load_${name}`)}
      </Typography>
    </Stack>
  ));
}

// Planned against real load. `items`: [{ key, label, icon, planned, real }]; a load can be null, not known.
// `fromTheEnd`: when they do not fit, the last ones are the ones in sight.
export function LoadBars({ items, height = 120, fromTheEnd = false }) {
  const { t, i18n } = useTranslation();
  const scroller = useRef(null);
  useEffect(() => {
    if (fromTheEnd) scroller.current.scrollLeft = scroller.current.scrollWidth;
  }, [fromTheEnd, items.length]);
  const top = Math.max(1, ...items.flatMap((item) => [item.planned || 0, item.real || 0]));
  const shown = (value) => (value === null ? '—' : value.toLocaleString(i18n.language));

  return (
    <Box ref={scroller} sx={{ overflowX: 'auto' }}>
      <Box
        sx={{
          gap: 0.5,
          display: 'grid',
          minWidth: items.length * 44,
          gridTemplateColumns: `repeat(${items.length}, minmax(0, 1fr))`,
        }}
      >
        {items.map((item) => (
          <Tooltip
            key={item.key}
            title={`${t('training_load_planned')}: ${shown(item.planned)} · ${t('training_load_real')}: ${shown(item.real)}`}
          >
            <Stack alignItems="center" sx={{ borderRadius: 1, '&:hover': { bgcolor: 'action.hover' } }}>
              <Stack
                direction="row"
                alignItems="flex-end"
                justifyContent="center"
                spacing="2px"
                sx={{ width: 1, height, borderBottom: (theme) => `solid 1px ${theme.palette.divider}` }}
              >
                {SERIES.map((name) => (
                  <Box
                    key={name}
                    sx={{
                      width: 14,
                      bgcolor: COLOR[name],
                      borderRadius: '4px 4px 0 0',
                      height: ((item[name] || 0) / top) * (height - 4),
                    }}
                  />
                ))}
              </Stack>
              <Stack direction="row" alignItems="center" spacing={0.25} sx={{ mt: 0.5, height: 20 }}>
                <Typography variant="caption" noWrap>
                  {item.label}
                </Typography>
                {item.icon}
              </Stack>
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                {shown(item.planned)}
              </Typography>
              <Typography variant="caption" sx={{ fontWeight: 'fontWeightSemiBold' }}>
                {shown(item.real)}
              </Typography>
            </Stack>
          </Tooltip>
        ))}
      </Box>
    </Box>
  );
}
