import { useTranslation } from 'react-i18next';
import { flushSync, createPortal } from 'react-dom';
import { useRef, useState, useEffect } from 'react';

import Box from '@mui/material/Box';
import Menu from '@mui/material/Menu';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import MenuItem from '@mui/material/MenuItem';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import ListItemText from '@mui/material/ListItemText';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import LinearProgress from '@mui/material/LinearProgress';

import { exportFileName } from 'src/utils/training-pdf';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';

import { useAuthContext } from 'src/auth/hooks';

import { download } from '../download';
import { createSignature } from './signature';
import { TacticalBoard } from '../tactical-board';
import { frameAt, timelineOf } from './animation';
import { useAuthorName } from '../use-author-name';
import { useTrainingPdf } from '../pdf/use-training-pdf';
import { recordVideo, VideoNotSupported } from './export-video';

// ----------------------------------------------------------------------

// The last step stays on for a moment before the video ends.
const LAST_SECONDS = 1;

// On a phone a video is sent rather than saved.
const canShare = (file) => window.matchMedia('(pointer: coarse)').matches && !!navigator.canShare?.({ files: [file] });

// `diagram`: { pitchMode, pitch, frames }. `getBoard`: the board being looked at. `authorId`: see useAuthorName.
export function ExportMenu({ diagram, dims, fileName, authorId, getBoard, disabled }) {
  const { t } = useTranslation();
  const { user } = useAuthContext();
  const author = useAuthorName(authorId);
  const { exporting, exportSteps, printer } = useTrainingPdf();
  const [anchor, setAnchor] = useState(null);
  // While the video is made: { frame: what is being drawn, progress: 0 to 1 }, and then { file } if it can be sent.
  const [video, setVideo] = useState(null);
  const boardRef = useRef(null);
  const abortRef = useRef(null);

  const { pitchMode, pitch, frames } = diagram;
  const single = frames.length < 2;
  const signature = { author, club: user?.accounts?.[user?.activeAccountId]?.name, light: pitch?.style === 'white' };

  useEffect(() => () => abortRef.current?.abort(), []);

  const exportVideo = async () => {
    const controller = new AbortController();
    abortRef.current = controller;
    const { total } = timelineOf(frames);
    let drawn = null;
    setVideo({ frame: frames[0], progress: 0 });
    try {
      const sign = await createSignature(signature);
      const blob = await recordVideo({
        dims,
        seconds: total + LAST_SECONDS,
        signal: controller.signal,
        onProgress: (progress) => setVideo((prev) => ({ ...prev, progress })),
        drawAt: async (seconds, canvas) => {
          const frame = frameAt(frames, Math.min(seconds, total), dims);
          if (frame === drawn) return; // still
          flushSync(() => setVideo((prev) => ({ ...prev, frame })));
          await boardRef.current.drawOn(canvas);
          sign(canvas);
          drawn = frame;
        },
      });
      const file = new File([blob], exportFileName(fileName, 'jugada', 'mp4'), { type: blob.type });
      if (canShare(file)) {
        setVideo({ file });
        return;
      }
      download(file, file.name);
      toast.success(t('board_video_ready'));
    } catch (error) {
      if (!controller.signal.aborted) {
        console.error(error);
        toast.error(t(error instanceof VideoNotSupported ? 'board_video_unsupported' : 'board_video_error'));
      }
    }
    setVideo(null);
  };

  const exportImage = async () => {
    const size = { width: dims.width * 2, height: dims.height * 2 };
    const canvas = Object.assign(document.createElement('canvas'), size);
    await getBoard().drawOn(canvas);
    (await createSignature(signature))(canvas);
    const blob = await new Promise((resolve) => {
      canvas.toBlob(resolve, 'image/png');
    });
    download(blob, exportFileName(fileName, 'jugada', 'png'));
  };

  const share = async () => {
    try {
      await navigator.share({ files: [video.file] });
      setVideo(null);
    } catch (error) {
      // Closing the menu of the phone is not a failure.
      if (error.name !== 'AbortError') toast.error(t('board_video_error'));
    }
  };

  const item = (icon, label, hint, action, off) => (
    <MenuItem
      disabled={off}
      onClick={() => {
        setAnchor(null);
        action();
      }}
    >
      <Iconify icon={icon} sx={{ mr: 1.5 }} />
      <ListItemText primary={label} secondary={hint} />
    </MenuItem>
  );

  return (
    <>
      <LoadingButton
        size="small"
        variant="soft"
        color="inherit"
        disabled={disabled}
        loading={exporting}
        loadingPosition="start"
        startIcon={<Iconify icon="solar:download-minimalistic-bold" />}
        onClick={(event) => setAnchor(event.currentTarget)}
      >
        {t('board_download')}
      </LoadingButton>
      <Menu open={!!anchor} anchorEl={anchor} onClose={() => setAnchor(null)}>
        {item(
          'solar:videocamera-record-bold',
          t('board_download_video'),
          t(single ? 'board_download_video_single' : 'board_download_video_hint'),
          exportVideo,
          single
        )}
        {item('solar:file-text-bold', t('board_download_pdf'), t('board_download_pdf_hint'), () =>
          exportSteps(fileName, diagram, author)
        )}
        {item('solar:gallery-bold', t('board_download_image'), t('board_download_image_hint'), exportImage)}
      </Menu>
      {printer}

      <Dialog fullWidth maxWidth="xs" open={!!video}>
        <DialogTitle>{t(video?.file ? 'board_video_ready' : 'board_video_making')}</DialogTitle>
        {video?.file ? (
          <DialogActions>
            <Button variant="soft" color="inherit" onClick={() => setVideo(null)}>
              {t('close')}
            </Button>
            <Button variant="soft" onClick={() => download(video.file, video.file.name)}>
              {t('board_download')}
            </Button>
            <Button variant="contained" onClick={share}>
              {t('board_share')}
            </Button>
          </DialogActions>
        ) : (
          <>
            <DialogContent>
              <LinearProgress
                variant="determinate"
                aria-label={t('board_video_making')}
                value={Math.round((video?.progress || 0) * 100)}
              />
            </DialogContent>
            <DialogActions>
              <Button variant="soft" color="inherit" onClick={() => abortRef.current?.abort()}>
                {t('cancel')}
              </Button>
            </DialogActions>
          </>
        )}
      </Dialog>

      {video?.frame &&
        createPortal(
          <Box aria-hidden sx={{ top: 0, left: -9999, width: 680, position: 'fixed', pointerEvents: 'none' }}>
            <TacticalBoard ref={boardRef} readOnly summary={false} value={{ pitchMode, pitch, ...video.frame }} />
          </Box>,
          document.body
        )}
    </>
  );
}
