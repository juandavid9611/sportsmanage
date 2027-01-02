import { memo } from 'react';

import Box from '@mui/material/Box';

import { tokenFootprint } from './geometry';
import { ARROW_MAP, TOKEN_MAP, DEFAULT_ZONE_COLOR } from './config';
import { ZoneShape, ArrowShape, TokenShape, DrawingShape } from './shapes';

// ----------------------------------------------------------------------
// Each tool as it will be seen on the pitch, drawn with the shapes of the board itself.

const SQUARE = { width: 40, height: 40 };
const LINE = { width: 56, height: 24, metersPerUnit: 10 / 44 };
const CENTER = { x: 50, y: 50 };
// The number says they are players; on the pitch each one gets its own.
const LABELS = {
  player_own: '10',
  player_rival: '4',
  player_c: '8',
  player_d: '6',
  goalkeeper: 'GK',
  joker: 'C',
  referee: 'A',
  text: 'Aa',
};

const ZONES = {
  zone_rect: { type: 'zone_rect', x: 18, y: 24, w: 64, h: 52 },
  zone_circle: { type: 'zone_circle', ...CENTER, r: 32 },
  zone_polygon: { type: 'zone_polygon', points: [{ x: 18, y: 70 }, { x: 34, y: 20 }, { x: 84, y: 34 }, { x: 72, y: 80 }] },
};

const SCRIBBLE = [[10, 70], [22, 30], [34, 40], [44, 75], [58, 60], [70, 25], [88, 40]].map(([x, y]) => ({ x, y }));

function drawingOf(tool) {
  if (tool.startsWith('arrow_')) {
    const type = tool.replace('arrow_', '');
    return <ArrowShape arrow={{ type, x1: 10, y1: 50, x2: ARROW_MAP[type].head === 'none' ? 90 : 84, y2: 50 }} dims={LINE} />;
  }
  if (tool === 'freehand') return <DrawingShape drawing={{ points: SCRIBBLE, color: '#212121' }} dims={LINE} />;
  if (ZONES[tool]) return <ZoneShape zone={{ ...ZONES[tool], color: DEFAULT_ZONE_COLOR, style: 'solid' }} dims={SQUARE} />;
  return <TokenShape token={{ type: tool, ...CENTER, label: LABELS[tool] || '' }} dims={SQUARE} />;
}

export const ToolPreview = memo(({ tool }) => {
  const piece = !!TOKEN_MAP[tool];
  const { width, height } = piece || ZONES[tool] ? SQUARE : LINE;
  // A big goal and a ball take up the same tile.
  const reach = piece ? tokenFootprint(tool) : width / 2;
  return (
    <Box
      component="svg"
      aria-hidden
      viewBox={piece ? `${20 - reach} ${20 - reach} ${reach * 2} ${reach * 2}` : `0 0 ${width} ${height}`}
      sx={{
        width,
        height,
        flexShrink: 0,
        display: 'block',
        borderRadius: 0.75,
        // The same in the dark theme: there are black pieces. The shadow outlines the white ones.
        bgcolor: 'grey.200',
        '& > g': { filter: 'drop-shadow(0 0 0.6px rgba(0, 0, 0, 0.7))' },
      }}
    >
      {drawingOf(tool)}
    </Box>
  );
});
