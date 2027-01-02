import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

// ----------------------------------------------------------------------

// The season keeps this one with another name.
export const contentLabel = (name) => `season_content_${name === 'set_pieces' ? 'setPieces' : name}`;

// What was worked (the bar) against what the mesocycle asked for (the line). `contents`: see contentsOf.
export function ContentBars({ contents }) {
  const { t } = useTranslation();
  const { items, minutes, tagged, enough } = contents;
  const planned = items.some((item) => item.target !== null);

  if (!tagged) {
    return (
      <Typography variant="body2" sx={{ color: 'text.secondary' }}>
        {t(minutes ? 'training_overview_contents_untagged' : 'training_overview_contents_empty')}
      </Typography>
    );
  }
  return (
    <Stack spacing={1.25}>
      {items.map(({ name, share, target }) => (
        <Box key={name}>
          <Stack direction="row" justifyContent="space-between" spacing={1}>
            <Typography variant="body2">{t(contentLabel(name))}</Typography>
            <Typography variant="body2" sx={{ color: 'text.secondary', fontVariantNumeric: 'tabular-nums' }}>
              <Box component="span" sx={{ color: 'text.primary', fontWeight: 'fontWeightSemiBold' }}>
                {`${share} %`}
              </Box>
              {target !== null && ` · ${t('training_overview_plan', { value: target })}`}
            </Typography>
          </Stack>
          <Box sx={{ mt: 0.5, height: 8, borderRadius: 1, position: 'relative', bgcolor: 'action.hover' }}>
            <Box sx={{ height: 1, width: `${share}%`, borderRadius: 1, bgcolor: 'primary.main' }} />
            {target !== null && (
              <Box
                sx={{
                  top: -3,
                  width: 3,
                  height: 14,
                  borderRadius: 1,
                  position: 'absolute',
                  left: `calc(${target}% - ${target > 50 ? 3 : 0}px)`,
                  bgcolor: 'text.primary',
                }}
              />
            )}
          </Box>
        </Box>
      ))}
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {[
          t(planned ? 'training_overview_contents_legend' : 'training_overview_contents_no_plan'),
          tagged < minutes && t('training_overview_contents_part', { tagged, minutes }),
          !enough && t('training_overview_contents_few'),
        ]
          .filter(Boolean)
          .join(' ')}
      </Typography>
    </Stack>
  );
}
