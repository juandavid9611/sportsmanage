import { useMemo } from 'react';

import Box from '@mui/material/Box';

import { PITCH } from '../board/config';
import { pitchLayout } from '../board/pitches';
import { readDiagram } from '../diagram-schema';
import { TacticalBoard } from '../tactical-board';

// ----------------------------------------------------------------------

// The first step of a drawing, as big as it fits in `height`.
export function DrawingPreview({ diagram, height }) {
  const { pitchMode, pitch, frames } = useMemo(() => readDiagram(diagram), [diagram]);
  const dims = pitch ? pitchLayout(pitch).dims : PITCH[pitchMode] || PITCH.half;
  return (
    <Box sx={{ width: `min(100%, ${Math.round((height * dims.width) / dims.height)}px)` }}>
      <TacticalBoard value={{ pitchMode, pitch, ...frames[0] }} readOnly summary={false} />
    </Box>
  );
}
