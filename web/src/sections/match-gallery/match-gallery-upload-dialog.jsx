import { useTranslation } from 'react-i18next';
import { useState, useEffect, useCallback } from 'react';

import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import Autocomplete from '@mui/material/Autocomplete';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import LinearProgress from '@mui/material/LinearProgress';

import { fDate } from 'src/utils/format-time';
import {
  matchLabel,
  GALLERY_ACCEPT,
  galleryFileProblem,
  galleryContentType,
  MAX_FILES_PER_UPLOAD,
} from 'src/utils/match-gallery';

import { uploadFileToS3 } from 'src/actions/filesS3';
import { addClubEventMedia, presignClubEventMedia } from 'src/actions/club-events';

import { Upload } from 'src/components/upload';
import { toast } from 'src/components/snackbar';

// ----------------------------------------------------------------------

// Uploads at a time: big videos go straight from disk, a few in parallel keep the connection busy.
const PARALLEL_UPLOADS = 3;

async function runLimited(tasks, limit) {
  let next = 0;
  const worker = async () => {
    while (next < tasks.length) {
      const task = tasks[next];
      next += 1;
      // eslint-disable-next-line no-await-in-loop
      await task();
    }
  };
  await Promise.all(Array.from({ length: Math.min(limit, tasks.length) }, worker));
}

// Picks a match and some photos or videos, uploads them straight to storage and appends them to the match's
// gallery. `matches`: the workspace's matches, newest first; `initialMatchId`: preselected (from a match card).
export function MatchGalleryUploadDialog({ open, onClose, matches, initialMatchId, workspaceId }) {
  const { t } = useTranslation();

  const [match, setMatch] = useState(null);
  const [files, setFiles] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [done, setDone] = useState(0);

  useEffect(() => {
    if (open) {
      setMatch(matches.find((m) => m.id === initialMatchId) ?? null);
      setFiles([]);
      setDone(0);
    }
    // Only when the dialog opens: the list revalidates while it is open.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initialMatchId]);

  const handleDrop = useCallback(
    (accepted) => {
      const problems = accepted.filter((file) => galleryFileProblem(file));
      if (problems.length) {
        toast.error(t('gallery_file_rejected', { names: problems.map((f) => f.name).join(', ') }));
      }
      const ok = accepted.filter((file) => !galleryFileProblem(file));
      setFiles((current) => {
        const next = [...current, ...ok];
        if (next.length > MAX_FILES_PER_UPLOAD) {
          toast.warning(t('gallery_too_many_files', { max: MAX_FILES_PER_UPLOAD }));
        }
        return next.slice(0, MAX_FILES_PER_UPLOAD);
      });
    },
    [t]
  );

  const handleRemove = useCallback(
    (file) => setFiles((current) => current.filter((f) => f !== file)),
    []
  );

  const handleClose = () => {
    if (!uploading) onClose();
  };

  const handleUpload = async () => {
    if (!match || !files.length) return;
    setUploading(true);
    setDone(0);
    try {
      const specs = files.map((file) => ({ file, contentType: galleryContentType(file) }));
      const uploads = await presignClubEventMedia(match.id, specs, workspaceId);
      await runLimited(
        uploads.map((upload, index) => async () => {
          await uploadFileToS3(specs[index].file, upload.url, {
            contentType: specs[index].contentType,
          });
          setDone((n) => n + 1);
        }),
        PARALLEL_UPLOADS
      );
      await addClubEventMedia(
        match.id,
        uploads.map((upload) => upload.key),
        workspaceId
      );
      toast.success(t('gallery_upload_success', { count: uploads.length }));
      onClose();
    } catch (error) {
      console.error('Gallery upload failed', error);
      toast.error(error?.message || t('gallery_upload_error'));
    } finally {
      setUploading(false);
    }
  };

  return (
    <Dialog fullWidth maxWidth="sm" open={open} onClose={handleClose}>
      <DialogTitle>{t('gallery_upload_title')}</DialogTitle>

      <DialogContent>
        <Stack spacing={3} sx={{ pt: 1 }}>
          <Autocomplete
            value={match}
            options={matches}
            disabled={uploading}
            onChange={(event, value) => setMatch(value)}
            isOptionEqualToValue={(option, value) => option.id === value.id}
            getOptionLabel={(option) => `${matchLabel(option)} · ${fDate(option.start_at)}`}
            noOptionsText={t('gallery_no_matches')}
            renderInput={(params) => <TextField {...params} label={t('gallery_match')} />}
          />

          <Upload
            multiple
            thumbnail
            accept={GALLERY_ACCEPT}
            value={files}
            disabled={uploading}
            onDrop={handleDrop}
            onRemove={uploading ? undefined : handleRemove}
            onRemoveAll={uploading || !files.length ? undefined : () => setFiles([])}
            helperText={
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                {t('gallery_upload_helper', { max: MAX_FILES_PER_UPLOAD })}
              </Typography>
            }
          />

          {uploading && (
            <Stack spacing={1}>
              <LinearProgress
                variant="determinate"
                value={files.length ? (done / files.length) * 100 : 0}
              />
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                {t('gallery_uploading', { done, total: files.length })}
              </Typography>
            </Stack>
          )}
        </Stack>
      </DialogContent>

      <DialogActions>
        <Button variant="soft" onClick={handleClose} disabled={uploading}>
          {t('cancel')}
        </Button>
        <LoadingButton
          variant="contained"
          loading={uploading}
          disabled={!match || !files.length}
          onClick={handleUpload}
        >
          {t('gallery_upload_submit', { count: files.length })}
        </LoadingButton>
      </DialogActions>
    </Dialog>
  );
}
