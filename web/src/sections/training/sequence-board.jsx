import { useTranslation } from 'react-i18next';
import { useRef, useMemo, useState, forwardRef, useCallback, useImperativeHandle } from 'react';

import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Tooltip from '@mui/material/Tooltip';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';

import { uuidv4 } from 'src/utils/uuidv4';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';

import { WHOLE } from './board/view';
import { PITCH } from './board/config';
import { layersOf } from './board/model';
import { ExportMenu } from './board/export-menu';
import { PitchSettings } from './board/pitch-settings';
import { pitchLayout, turnDrawing } from './board/pitches';
import { usePlayback, PlayerControls } from './board/player';
import { TacticalBoard, DEFAULT_SETTINGS } from './tactical-board';
import { readDiagram, writeDiagram, isNewerDiagram } from './diagram-schema';
import { stepAt, frameAt, stepAfter, timelineOf, MOVING_ARROWS, DURATION_OPTIONS } from './board/animation';

// ----------------------------------------------------------------------
// A "sequence" is several tactical-board snapshots (frames) played back in
// order, so a coach can animate a play instead of only drawing one static
// diagram. tactical-board.jsx stays a single-diagram editor: this wrapper
// manages the frame list and, for playback, feeds it the drawing at each
// moment (board/animation.js) as a read-only `value`.

function emptyFrame(id) {
  return { id, tokens: [], arrows: [], zones: [], drawings: [] };
}

export const SequenceBoard = forwardRef(
  ({ value, onChange, readOnly = false, fileName = 'diagrama', authorId }, ref) => {
    const { t } = useTranslation();
    const editorRef = useRef(null);
    const playerRef = useRef(null);
    const [expanded, setExpanded] = useState(false);
    const [trails, setTrails] = useState(false);
    // How the person is looking at the drawing. It is not part of it, and it stays the same from one step to another.
    const [settings, setSettings] = useState(DEFAULT_SETTINGS);

    const { pitchMode, pitch, frames, activeFrameId, extra } = useMemo(() => readDiagram(value), [value]);
    const activeIndex = Math.max(
      0,
      frames.findIndex((frame) => frame.id === activeFrameId)
    );
    const activeFrame = frames[activeIndex] || emptyFrame(activeFrameId);

    const dims = pitch ? pitchLayout(pitch).dims : PITCH[pitchMode] || PITCH.half;
    const { starts, total } = timelineOf(frames);
    const player = usePlayback(total, readOnly ? 'stay' : 'leave');
    // A drawing with a single step has nothing to play.
    const moment = frames.length > 1 ? player.time : null;
    const shownIndex = moment === null ? activeIndex : stepAt(frames, moment).index;

    const handleEditorChange = useCallback(
      (edited) => {
        const nextFrames = frames.map((frame) =>
          frame.id === activeFrameId
            ? { ...frame, tokens: edited.tokens, arrows: edited.arrows, zones: edited.zones, drawings: edited.drawings }
            : frame
        );
        onChange?.(writeDiagram({ pitchMode, pitch, frames: nextFrames, activeFrameId, extra }));
      },
      [frames, activeFrameId, pitchMode, pitch, extra, onChange]
    );

    // The pitch is the same in every step, so turning it turns the pieces of all of them.
    const handlePitchChange = (next) => {
      const vertical = next.orientation === 'vertical';
      const before = pitch ? pitchLayout(pitch).dims : PITCH[pitchMode];
      const turned = vertical !== (pitch?.orientation === 'vertical');
      if (turned || next.area !== pitch?.area) setSettings((prev) => ({ ...prev, view: WHOLE }));
      const nextFrames = turned
        ? frames.map((frame) => ({ ...frame, ...turnDrawing(layersOf(frame), vertical, before, pitchLayout(next).dims) }))
        : frames;
      onChange?.(writeDiagram({ pitchMode, pitch: next, frames: nextFrames, activeFrameId, extra }));
    };

    const handleSelectFrame = useCallback(
      (id) => {
        if (id !== activeFrameId) onChange?.(writeDiagram({ pitchMode, pitch, frames, activeFrameId: id, extra }));
      },
      [frames, activeFrameId, pitchMode, pitch, extra, onChange]
    );

    const handleAddFrame = () => {
      const next = stepAfter({ ...activeFrame, ...layersOf(activeFrame) }, dims, uuidv4());
      if (next.arrows.some((arrow) => MOVING_ARROWS.includes(arrow.type))) toast.info(t('board_arrows_unused'));
      const nextFrames = [...frames.slice(0, activeIndex + 1), next, ...frames.slice(activeIndex + 1)];
      onChange?.(writeDiagram({ pitchMode, pitch, frames: nextFrames, activeFrameId: next.id, extra }));
    };

    const handleDuration = (evt) => {
      const seconds = Number(evt.target.value);
      const nextFrames = frames.map((frame) => {
        if (frame.id !== activeFrameId) return frame;
        const { duration, ...rest } = frame;
        return seconds ? { ...rest, duration: seconds } : rest;
      });
      onChange?.(writeDiagram({ pitchMode, pitch, frames: nextFrames, activeFrameId, extra }));
    };

    const handleDuplicateFrame = useCallback(
      (id) => {
        const index = frames.findIndex((frame) => frame.id === id);
        if (index === -1) return;
        const clone = { ...frames[index], id: uuidv4() };
        const nextFrames = [...frames.slice(0, index + 1), clone, ...frames.slice(index + 1)];
        onChange?.(writeDiagram({ pitchMode, pitch, frames: nextFrames, activeFrameId: clone.id, extra }));
      },
      [frames, pitchMode, pitch, extra, onChange]
    );

    const handleDeleteFrame = useCallback(
      (id) => {
        if (frames.length <= 1) return;
        const index = frames.findIndex((frame) => frame.id === id);
        const nextFrames = frames.filter((frame) => frame.id !== id);
        const nextActiveId =
          id === activeFrameId ? (nextFrames[Math.max(0, index - 1)] || nextFrames[0]).id : activeFrameId;
        onChange?.(writeDiagram({ pitchMode, pitch, frames: nextFrames, activeFrameId: nextActiveId, extra }));
      },
      [frames, activeFrameId, pitchMode, pitch, extra, onChange]
    );

    useImperativeHandle(ref, () => ({ getPngDataUrl: () => editorRef.current?.getPngDataUrl() }), []);

    if (isNewerDiagram(value)) return <Alert severity="warning">{t('training_diagram_newer')}</Alert>;

    // Looking at it without editing, a step is a moment of the play: choosing it does not change what is stored.
    const chooseStep = (index) => {
      if (readOnly) {
        player.seek(starts[index]);
        return;
      }
      player.leave();
      handleSelectFrame(frames[index].id);
    };
    const editing = !readOnly && moment === null;
    const isLast = activeIndex === frames.length - 1;
    const duration = activeFrame.duration || '';

    return (
      <Stack
        spacing={1.5}
        data-board-expanded={expanded || undefined}
        sx={
          expanded
            ? {
                inset: 0,
                p: { xs: 1.5, md: 3 },
                position: 'fixed',
                overflow: 'auto',
                bgcolor: 'background.default',
                zIndex: (theme) => theme.zIndex.drawer + 1,
              }
            : undefined
        }
      >
        <Stack direction="row" spacing={0.75} alignItems="center" flexWrap="wrap" useFlexGap>
            <Iconify icon="mdi:movie-open-outline" width={16} sx={{ color: 'text.disabled', flexShrink: 0 }} />

            {frames.map((frame, index) => (
              <Chip
                key={frame.id}
                label={index + 1}
                aria-label={t('board_step', { number: index + 1 })}
                color={index === shownIndex ? 'primary' : 'default'}
                variant={index === shownIndex ? 'filled' : 'outlined'}
                onClick={() => chooseStep(index)}
                onDelete={editing && frames.length > 1 ? () => handleDeleteFrame(frame.id) : undefined}
                deleteIcon={
                  <Iconify icon="mingcute:close-line" aria-label={t('board_delete_step', { number: index + 1 })} />
                }
              />
            ))}

            {!readOnly && (
              <Tooltip title={t('board_next_step_hint')}>
                <span>
                  <Button
                    size="small"
                    variant="soft"
                    color="primary"
                    disabled={!editing}
                    onClick={handleAddFrame}
                    startIcon={<Iconify icon="mingcute:add-line" />}
                  >
                    {t('board_next_step')}
                  </Button>
                </span>
              </Tooltip>
            )}

            {!readOnly && frames.length > 1 && (
              <>
                <Tooltip title={t('label_duplicate_frame')}>
                  <span>
                    <IconButton
                      size="small"
                      aria-label={t('label_duplicate_frame')}
                      onClick={() => handleDuplicateFrame(activeFrameId)}
                      disabled={!editing}
                    >
                      <Iconify icon="mdi:content-duplicate" />
                    </IconButton>
                  </span>
                </Tooltip>
                <Tooltip title={t('board_trails')}>
                  <span>
                    <IconButton
                      size="small"
                      color={trails ? 'primary' : 'default'}
                      aria-pressed={trails}
                      aria-label={t('board_trails')}
                      onClick={() => setTrails(!trails)}
                      disabled={!editing}
                    >
                      <Iconify icon="mdi:map-marker-path" />
                    </IconButton>
                  </span>
                </Tooltip>
                {!isLast && (
                  <TextField
                    select
                    size="small"
                    value={duration}
                    disabled={!editing}
                    onChange={handleDuration}
                    label={t('board_step_time', { number: activeIndex + 2 })}
                    InputLabelProps={{ shrink: true }}
                    SelectProps={{ displayEmpty: true }}
                    sx={{ minWidth: 170 }}
                  >
                    <MenuItem value="">{t('board_step_time_normal')}</MenuItem>
                    {/* One stored with another time keeps it. */}
                    {[...new Set([...DURATION_OPTIONS, ...(duration ? [duration] : [])])]
                      .sort((a, b) => a - b)
                      .map((seconds) => (
                        <MenuItem key={seconds} value={seconds}>
                          {t('board_seconds', { value: seconds })}
                        </MenuItem>
                      ))}
                  </TextField>
                )}
              </>
            )}

            <Box sx={{ ml: 'auto' }}>
              <ExportMenu
                dims={dims}
                fileName={fileName}
                disabled={player.playing}
                diagram={{ pitchMode, pitch, frames }}
                authorId={authorId}
                getBoard={() => playerRef.current || editorRef.current}
              />
            </Box>

            <Tooltip title={t(expanded ? 'board_collapse' : 'board_expand')}>
              <IconButton
                size="small"
                aria-label={t(expanded ? 'board_collapse' : 'board_expand')}
                onClick={() => {
                  setExpanded(!expanded);
                  setSettings((prev) => ({ ...prev, view: WHOLE }));
                }}
              >
                <Iconify icon={expanded ? 'mdi:fullscreen-exit' : 'mdi:fullscreen'} />
              </IconButton>
            </Tooltip>
        </Stack>

        {!readOnly && frames.length === 1 && (
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            {t('board_animate_hint')}
          </Typography>
        )}

        {frames.length > 1 && <PlayerControls player={player} starts={starts} />}
        {!readOnly && moment !== null && !player.playing && (
          <Button size="small" variant="soft" onClick={player.leave} sx={{ alignSelf: 'flex-start' }}>
            {t('board_keep_editing')}
          </Button>
        )}

        <Box sx={{ display: moment === null ? 'block' : 'none' }}>
          {/* Remounts the editor per frame — without this it kept its own
              undo/redo history across frame switches, so an Undo after
              switching frames silently overwrote the new frame with the
              previous one's content. */}
          <TacticalBoard
            key={`${activeFrameId}-${pitch?.orientation}`}
            pitchControl={!readOnly && <PitchSettings pitch={pitch} onChange={handlePitchChange} />}
            ref={editorRef}
            value={{ pitchMode, pitch, ...activeFrame }}
            previous={trails && !readOnly ? frames[activeIndex - 1] : undefined}
            readOnly={readOnly}
            onChange={handleEditorChange}
            expanded={expanded}
            onCollapse={() => setExpanded(false)}
            settings={settings}
            onSettings={setSettings}
          />
        </Box>

        {moment !== null && (
          <TacticalBoard
            ref={playerRef}
            readOnly
            expanded={expanded}
            settings={{ ...settings, view: WHOLE }}
            onCollapse={() => setExpanded(false)}
            value={{ pitchMode, pitch, ...frameAt(frames, moment, dims) }}
          />
        )}
      </Stack>
    );
  }
);

SequenceBoard.displayName = 'SequenceBoard';
