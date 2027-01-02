import { useTranslation } from 'react-i18next';

import Typography from '@mui/material/Typography';

import { isPlaying } from './config';
import { zoneMeasures, isInsideZone, areaPerPlayer } from './pitches';

// ----------------------------------------------------------------------

// The real size of the space (or of the selected zone) and what it leaves for each player.
export function BoardSummary({ layout, tokens, zone }) {
  const { t } = useTranslation();
  const { view, dims } = layout;
  const measures = zone
    ? zoneMeasures(zone, dims)
    : { length: view.length, width: view.width, area: view.length * view.width };
  const players = tokens.filter((token) => isPlaying(token) && (!zone || isInsideZone(token, zone, dims))).length;
  const each = areaPerPlayer(measures.area, players);
  const number = (value) => value.toLocaleString(undefined, { maximumFractionDigits: 1 });

  return (
    <Typography variant="caption" sx={{ color: 'text.secondary' }}>
      {[
        zone && t('board_zone'),
        measures.length && t('board_size', { length: number(measures.length), width: number(measures.width) }),
        t('board_area_total', { area: number(Math.round(measures.area)) }),
        players > 0 && t('board_players', { count: players }),
        each && t('board_area_each', { area: number(each) }),
      ]
        .filter(Boolean)
        .join(' · ')}
    </Typography>
  );
}
