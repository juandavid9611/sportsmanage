import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import MenuItem from '@mui/material/MenuItem';
import Collapse from '@mui/material/Collapse';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';

import { fDateTime } from 'src/utils/format-time';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';

// ----------------------------------------------------------------------

const KIND_COLOR = {
  submitted: 'warning',
  approved: 'success',
  changes_requested: 'error',
  new_version: 'info',
};

// Comments and history of a plan. `targets`: [{ id, title }], what a comment can be about besides the whole plan, and
// `targetOf(row)` the id of the one it was. `onSend({ text, targetId, replyTo })`, `onResolve(row)`: promises.
export function PlanHistory({
  history,
  error,
  targets,
  targetOf,
  wholeLabel,
  onSend,
  onResolve,
  renderSnapshot,
}) {
  const { t } = useTranslation();
  const [replyTo, setReplyTo] = useState(null);

  const titles = Object.fromEntries((targets || []).map((target) => [target.id, target.title]));
  const comments = history.filter((row) => row.kind === 'comment');
  const roots = comments.filter((row) => !row.replyTo);
  const steps = history.filter((row) => row.kind !== 'comment').reverse();

  const send = async (comment) => {
    try {
      await onSend(comment);
      setReplyTo(null);
      return true;
    } catch (failure) {
      console.error(failure);
      toast.error(t('training_week_action_error'));
      return false;
    }
  };

  const resolve = async (row) => {
    try {
      await onResolve(row);
    } catch (failure) {
      console.error(failure);
      toast.error(t('training_week_action_error'));
    }
  };

  const who = (row) => (
    <Typography variant="caption" sx={{ color: 'text.secondary' }}>
      {`${row.authorName || t('training_week_unknown_author')} · ${fDateTime(row.createdAt)}`}
    </Typography>
  );

  return (
    <Stack spacing={3}>
      <Card sx={{ p: { xs: 2, md: 3 } }}>
        <Typography variant="h6" sx={{ mb: 2 }}>
          {t('training_week_comments')}
        </Typography>
        {error && <Alert severity="error">{t('training_week_load_error')}</Alert>}

        <Stack spacing={2}>
          {roots.map((row) => (
            <Stack
              key={row.id}
              spacing={1}
              sx={{ p: 2, borderRadius: 1.5, bgcolor: (theme) => theme.palette.background.neutral }}
            >
              <Stack
                direction="row"
                useFlexGap
                spacing={1}
                alignItems="center"
                sx={{ flexWrap: 'wrap' }}
              >
                {who(row)}
                {targets && targetOf(row) && (
                  <Label>{titles[targetOf(row)] || t('training_week_session_gone')}</Label>
                )}
                {row.resolved && <Label color="success">{t('training_week_resolved')}</Label>}
              </Stack>
              <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>
                {row.text}
              </Typography>
              {comments
                .filter((reply) => reply.replyTo === row.id)
                .map((reply) => (
                  <Stack
                    key={reply.id}
                    sx={{ pl: 2, borderLeft: (theme) => `solid 2px ${theme.palette.divider}` }}
                  >
                    {who(reply)}
                    <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>
                      {reply.text}
                    </Typography>
                  </Stack>
                ))}
              {replyTo === row.id ? (
                <CommentBox autoFocus onSend={(text) => send({ text, replyTo: row.id })} />
              ) : (
                <Stack direction="row" spacing={1}>
                  <Button size="small" onClick={() => setReplyTo(row.id)}>
                    {t('training_week_reply')}
                  </Button>
                  <Button size="small" color="inherit" onClick={() => resolve(row)}>
                    {t(row.resolved ? 'training_week_reopen' : 'training_week_resolve')}
                  </Button>
                </Stack>
              )}
            </Stack>
          ))}
          <CommentBox
            root
            targets={targets}
            wholeLabel={wholeLabel}
            onSend={(text, targetId) => send({ text, targetId })}
          />
        </Stack>
      </Card>

      {steps.length > 0 && (
        <Card sx={{ p: { xs: 2, md: 3 } }}>
          <Typography variant="h6" sx={{ mb: 2 }}>
            {t('training_week_history')}
          </Typography>
          <Stack spacing={2}>
            {steps.map((row) => (
              <Stack key={row.id} spacing={0.5}>
                <Stack
                  direction="row"
                  useFlexGap
                  spacing={1}
                  alignItems="center"
                  sx={{ flexWrap: 'wrap' }}
                >
                  <Label color={KIND_COLOR[row.kind]}>{t(`training_week_event_${row.kind}`)}</Label>
                  <Label variant="outlined">
                    {t('training_week_version', { count: row.version })}
                  </Label>
                  {row.late && <Label color="error">{t('training_week_late')}</Label>}
                  {row.selfReviewed && <Label color="info">{t('training_self_reviewed')}</Label>}
                  {targets && targetOf(row) && (
                    <Label>{titles[targetOf(row)] || t('training_week_session_gone')}</Label>
                  )}
                  {who(row)}
                </Stack>
                {row.text && <Typography variant="body2">{row.text}</Typography>}
                {row.kind === 'changes_requested' &&
                  row.sessions.map((session) => (
                    <Typography key={session.id} variant="body2" sx={{ color: 'text.secondary' }}>
                      {`${session.title}: ${session.comment}`}
                    </Typography>
                  ))}
                {row.snapshot && <Snapshot>{renderSnapshot(row)}</Snapshot>}
              </Stack>
            ))}
          </Stack>
        </Card>
      )}
    </Stack>
  );
}

// ----------------------------------------------------------------------

function CommentBox({ root, targets, wholeLabel, onSend, autoFocus }) {
  const { t } = useTranslation();
  const [text, setText] = useState('');
  const [targetId, setTargetId] = useState('');
  const [sending, setSending] = useState(false);

  const handleSend = async () => {
    setSending(true);
    const ok = await onSend(text.trim(), targetId || undefined);
    setSending(false);
    if (ok) setText('');
  };

  return (
    <Stack spacing={1} alignItems="flex-start">
      {targets?.length > 0 && (
        <TextField
          select
          size="small"
          label={t('training_week_comment_about')}
          value={targetId}
          onChange={(event) => setTargetId(event.target.value)}
          InputLabelProps={{ shrink: true }}
          SelectProps={{ displayEmpty: true }}
          sx={{ minWidth: 220 }}
        >
          <MenuItem value="">{wholeLabel}</MenuItem>
          {targets.map((target) => (
            <MenuItem key={target.id} value={target.id}>
              {target.title}
            </MenuItem>
          ))}
        </TextField>
      )}
      <TextField
        fullWidth
        multiline
        size="small"
        autoFocus={autoFocus}
        label={t(root ? 'training_week_comment' : 'training_week_reply')}
        value={text}
        onChange={(event) => setText(event.target.value)}
        inputProps={{ maxLength: 2000 }}
      />
      <LoadingButton
        size="small"
        variant="soft"
        loading={sending}
        disabled={!text.trim()}
        onClick={handleSend}
      >
        {t('training_week_comment_send')}
      </LoadingButton>
    </Stack>
  );
}

// ----------------------------------------------------------------------

// The approved plan that a new version replaced.
function Snapshot({ children }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <div>
      <Button size="small" color="inherit" onClick={() => setOpen(!open)}>
        {t(open ? 'training_week_less' : 'training_week_see_previous')}
      </Button>
      <Collapse in={open}>
        <Stack
          spacing={1}
          sx={{ p: 2, borderRadius: 1.5, bgcolor: (theme) => theme.palette.background.neutral }}
        >
          {children}
        </Stack>
      </Collapse>
    </div>
  );
}
