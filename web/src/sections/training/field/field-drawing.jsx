import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';

import { Iconify } from 'src/components/iconify';

import { PITCH } from '../board/config';
import { usePlayback } from '../board/player';
import { pitchLayout } from '../board/pitches';
import { readDiagram } from '../diagram-schema';
import { TacticalBoard } from '../tactical-board';
import { stepAt, frameAt, timelineOf } from '../board/animation';

// ----------------------------------------------------------------------

// The drawing of an exercise to show it to the players: as big as it fits, and one button for the animation.
export function FieldDrawing({ diagram, maxHeight }) {
  const { t } = useTranslation();
  const { pitchMode, pitch, frames } = useMemo(() => readDiagram(diagram), [diagram]);
  const dims = pitch ? pitchLayout(pitch).dims : PITCH[pitchMode] || PITCH.half;
  const { total } = timelineOf(frames);
  const player = usePlayback(total, 'stay');
  const moves = frames.length > 1;
  const time = moves ? player.time ?? 0 : 0;

  return (
    <Stack spacing={1} alignItems="center">
      <Box sx={{ width: 1, maxWidth: `calc(${maxHeight} * ${dims.width / dims.height})` }}>
        <TacticalBoard
          readOnly
          summary={false}
          value={{ pitchMode, pitch, ...(moves ? frameAt(frames, time, dims) : frames[0]) }}
        />
      </Box>
      {moves && (
        <Button
          size="large"
          variant="soft"
          onClick={player.playing ? player.pause : player.play}
          startIcon={<Iconify icon={player.playing ? 'solar:pause-bold' : 'solar:play-bold'} />}
        >
          {player.time === null
            ? t('training_field_play')
            : t('training_field_step', { count: stepAt(frames, time).index + 1, total: frames.length })}
        </Button>
      )}
    </Stack>
  );
}
