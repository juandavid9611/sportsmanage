import { useTranslation } from 'react-i18next';
import { useRef, useState, useEffect } from 'react';

import Stack from '@mui/material/Stack';
import Slider from '@mui/material/Slider';
import Tooltip from '@mui/material/Tooltip';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';

import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

const SPEED_OPTIONS = [0.5, 1, 2];

// `time`: the moment being seen, or null while the drawing is not being played. `onEnd`: 'stay' or 'leave'.
export function usePlayback(total, onEnd) {
  const [time, setTime] = useState(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [loop, setLoop] = useState(false);
  const timeRef = useRef(0);

  const show = (next) => {
    timeRef.current = next ?? 0;
    setTime(next);
  };

  useEffect(() => {
    if (!playing) return undefined;
    let last = performance.now();
    let request;
    const tick = (now) => {
      // After a pause of the browser it goes on from where it was.
      const next = timeRef.current + (Math.min(Math.max(now - last, 0), 250) / 1000) * speed;
      last = now;
      if (next >= total && !loop) {
        setPlaying(false);
        show(onEnd === 'stay' ? total : null);
        return;
      }
      show(next >= total ? 0 : next);
      request = requestAnimationFrame(tick);
    };
    request = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(request);
  }, [playing, speed, loop, total, onEnd]);

  return {
    time,
    total,
    playing,
    speed,
    setSpeed,
    loop,
    setLoop,
    play: () => {
      if (time === null || time >= total) show(0);
      setPlaying(true);
    },
    pause: () => setPlaying(false),
    seek: (next) => {
      setPlaying(false);
      show(next);
    },
    leave: () => {
      setPlaying(false);
      show(null);
    },
  };
}

const clock = (seconds) => `${seconds.toFixed(1)} s`;

export function PlayerControls({ player, starts }) {
  const { t } = useTranslation();
  const { time, total, playing, speed, loop } = player;
  const playLabel = t(playing ? 'board_pause' : 'board_play');

  return (
    <Stack direction="row" alignItems="center" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
      <Tooltip title={playLabel}>
        <IconButton
          aria-label={playLabel}
          onClick={playing ? player.pause : player.play}
          sx={{
            width: 44,
            height: 44,
            color: 'primary.contrastText',
            bgcolor: 'primary.main',
            '&:hover': { bgcolor: 'primary.dark' },
          }}
        >
          <Iconify icon={playing ? 'solar:pause-bold' : 'solar:play-bold'} />
        </IconButton>
      </Tooltip>

      <Slider
        size="small"
        min={0}
        max={total}
        step={0.05}
        value={time ?? 0}
        aria-label={t('board_timeline')}
        getAriaValueText={clock}
        marks={starts.map((value) => ({ value }))}
        onChange={(_, next) => player.seek(next)}
        sx={{ flex: '1 1 140px', mx: 1 }}
      />
      <Typography variant="caption" sx={{ color: 'text.secondary', fontVariantNumeric: 'tabular-nums' }}>
        {`${(time ?? 0).toFixed(1)} / ${clock(total)}`}
      </Typography>

      <Tooltip title={t('board_loop')}>
        <ToggleButton
          size="small"
          value="loop"
          selected={loop}
          color="primary"
          aria-label={t('board_loop')}
          onChange={() => player.setLoop(!loop)}
        >
          <Iconify icon="solar:repeat-bold" width={18} />
        </ToggleButton>
      </Tooltip>
      <ToggleButtonGroup
        exclusive
        size="small"
        value={speed}
        aria-label={t('board_speed')}
        onChange={(_, next) => next && player.setSpeed(next)}
      >
        {SPEED_OPTIONS.map((option) => (
          <ToggleButton key={option} value={option} sx={{ px: 1, fontSize: 12 }}>
            {`${option}x`}
          </ToggleButton>
        ))}
      </ToggleButtonGroup>
    </Stack>
  );
}
