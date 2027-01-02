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

import { fDate, fDateTime } from 'src/utils/format-time';

import { commentWeek, useGetWeekHistory, resolveWeekComment } from 'src/actions/microcycles';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';

// ----------------------------------------------------------------------

const KIND_COLOR = { submitted: 'warning', approved: 'success', changes_requested: 'error', new_version: 'info' };

export function WeekHistory({ week, workspaceId }) {
  const { t } = useTranslation();
  const { history, historyError } = useGetWeekHistory(workspaceId, week.id);
  const [replyTo, setReplyTo] = useState(null);

  const titles = Object.fromEntries(week.sessions.map((session) => [session.id, session.title]));
  const comments = history.filter((row) => row.kind === 'comment');
  const roots = comments.filter((row) => !row.replyTo);
  const steps = history.filter((row) => row.kind !== 'comment').reverse();

  const send = async (comment) => {
    try {
      await commentWeek(week.id, comment, workspaceId);
      setReplyTo(null);
      return true;
    } catch (error) {
      console.error(error);
      toast.error(t('training_week_action_error'));
      return false;
    }
  };

  const resolve = async (row) => {
    try {
      await resolveWeekComment(week.id, row.id, !row.resolved, workspaceId);
    } catch (error) {
      console.error(error);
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
        {historyError && <Alert severity="error">{t('training_week_load_error')}</Alert>}

        <Stack spacing={2}>
          {roots.map((row) => (
            <Stack
              key={row.id}
              spacing={1}
              sx={{ p: 2, borderRadius: 1.5, bgcolor: (theme) => theme.palette.background.neutral }}
            >
              <Stack direction="row" useFlexGap spacing={1} alignItems="center" sx={{ flexWrap: 'wrap' }}>
                {who(row)}
                {row.sessionId && <Label>{titles[row.sessionId] || t('training_week_session_gone')}</Label>}
                {row.resolved && <Label color="success">{t('training_week_resolved')}</Label>}
              </Stack>
              <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>
                {row.text}
              </Typography>
              {comments
                .filter((reply) => reply.replyTo === row.id)
                .map((reply) => (
                  <Stack key={reply.id} sx={{ pl: 2, borderLeft: (theme) => `solid 2px ${theme.palette.divider}` }}>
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
          <CommentBox sessions={week.sessions} onSend={(text, sessionId) => send({ text, sessionId })} />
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
                <Stack direction="row" useFlexGap spacing={1} alignItems="center" sx={{ flexWrap: 'wrap' }}>
                  <Label color={KIND_COLOR[row.kind]}>{t(`training_week_event_${row.kind}`)}</Label>
                  <Label variant="outlined">{t('training_week_version', { count: row.version })}</Label>
                  {row.late && <Label color="error">{t('training_week_late')}</Label>}
                  {row.selfReviewed && <Label color="info">{t('training_self_reviewed')}</Label>}
                  {who(row)}
                </Stack>
                {row.text && <Typography variant="body2">{row.text}</Typography>}
                {row.kind === 'changes_requested' &&
                  row.sessions.map((session) => (
                    <Typography key={session.id} variant="body2" sx={{ color: 'text.secondary' }}>
                      {`${session.title}: ${session.comment}`}
                    </Typography>
                  ))}
                {row.snapshot && <Snapshot snapshot={row.snapshot} />}
              </Stack>
            ))}
          </Stack>
        </Card>
      )}
    </Stack>
  );
}

// ----------------------------------------------------------------------

function CommentBox({ sessions, onSend, autoFocus }) {
  const { t } = useTranslation();
  const [text, setText] = useState('');
  const [sessionId, setSessionId] = useState('');
  const [sending, setSending] = useState(false);

  const handleSend = async () => {
    setSending(true);
    const ok = await onSend(text.trim(), sessionId || undefined);
    setSending(false);
    if (ok) setText('');
  };

  return (
    <Stack spacing={1} alignItems="flex-start">
      {sessions && (
        <TextField
          select
          size="small"
          label={t('training_week_comment_about')}
          value={sessionId}
          onChange={(event) => setSessionId(event.target.value)}
          InputLabelProps={{ shrink: true }}
          SelectProps={{ displayEmpty: true }}
          sx={{ minWidth: 220 }}
        >
          <MenuItem value="">{t('training_week_whole')}</MenuItem>
          {sessions.map((session) => (
            <MenuItem key={session.id} value={session.id}>
              {session.title}
            </MenuItem>
          ))}
        </TextField>
      )}
      <TextField
        fullWidth
        multiline
        size="small"
        autoFocus={autoFocus}
        label={t(sessions ? 'training_week_comment' : 'training_week_reply')}
        value={text}
        onChange={(event) => setText(event.target.value)}
        inputProps={{ maxLength: 2000 }}
      />
      <LoadingButton size="small" variant="soft" loading={sending} disabled={!text.trim()} onClick={handleSend}>
        {t('training_week_comment_send')}
      </LoadingButton>
    </Stack>
  );
}

// ----------------------------------------------------------------------

// The approved plan that a new version replaced (texts only, without drawings).
function Snapshot({ snapshot }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <div>
      <Button size="small" color="inherit" onClick={() => setOpen(!open)}>
        {t(open ? 'training_week_less' : 'training_week_see_previous')}
      </Button>
      <Collapse in={open}>
        <Stack spacing={1} sx={{ p: 2, borderRadius: 1.5, bgcolor: (theme) => theme.palette.background.neutral }}>
          {snapshot.week.objective && <Typography variant="body2">{snapshot.week.objective}</Typography>}
          {snapshot.sessions.map((session) => (
            <div key={session.id}>
              <Typography variant="subtitle2">{`${fDate(session.date)} · ${session.title}`}</Typography>
              {session.exercises.map((exercise, index) => (
                // eslint-disable-next-line react/no-array-index-key
                <Typography key={index} variant="caption" component="div" sx={{ color: 'text.secondary' }}>
                  {[`${exercise.name} (${exercise.duration_minutes || 0} min)`, exercise.instructions]
                    .filter(Boolean)
                    .join(' — ')}
                </Typography>
              ))}
            </div>
          ))}
        </Stack>
      </Collapse>
    </div>
  );
}
