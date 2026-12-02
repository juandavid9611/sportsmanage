import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Typography from '@mui/material/Typography';
import DialogTitle from '@mui/material/DialogTitle';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import CircularProgress from '@mui/material/CircularProgress';

import { jerseyGrid, isJerseyNumber, jerseyStatusKey } from 'src/utils/jersey-numbers';

import { refreshJerseyNumbers } from 'src/actions/jersey-numbers';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------
// The shirt number of one combo: the chosen number (or a call to choose it) and a dialog with the 0..99 grid of
// the active category. Taken and reserved-for-someone-else numbers are disabled and greyed, the caller's own
// (held or reserved for them) are highlighted. Used on the combo page (before adding to the cart) and on each
// combo line of the cart (to change it, and to flag a number someone else got meanwhile). The API checks the
// choice again on the order.
//
// `blocked`: the chosen number is no longer available. `errorText`: a form error to show (e.g. not chosen yet).
// `error`: the numbers could not be read (inline message with Reintentar). `noWorkspace`: the player has no
// category, so there are no numbers to choose from.

export function JerseyNumberPicker({
  value,
  blocked,
  errorText,
  board,
  loading,
  error,
  workspaceName,
  noWorkspace,
  onChange,
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const chosen = isJerseyNumber(value);

  return (
    <Stack spacing={0.5} alignItems="flex-start">
      <Stack direction="row" alignItems="center" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 0.5 }}>
        {chosen && (
          <Label color={blocked ? 'error' : 'info'} startIcon={<Iconify icon="mdi:tshirt-crew" />}>
            {t('label_jersey_number_chosen', { number: value })}
          </Label>
        )}
        <Button
          size="small"
          variant={chosen ? 'soft' : 'contained'}
          color={blocked || !chosen ? 'error' : 'inherit'}
          onClick={() => setOpen(true)}
        >
          {chosen ? t('label_jersey_number_change') : t('label_jersey_number_choose')}
        </Button>
      </Stack>
      {(blocked || errorText) && (
        <Typography variant="caption" sx={{ color: 'error.main' }}>
          {blocked ? t('label_jersey_number_blocked', { number: value }) : errorText}
        </Typography>
      )}
      {noWorkspace && (
        <Typography variant="caption" sx={{ color: 'text.secondary' }}>
          {t('label_jersey_needs_category')}
        </Typography>
      )}
      {!noWorkspace && error && (
        <Stack direction="row" alignItems="center" spacing={1}>
          <Typography variant="caption" sx={{ color: 'error.main' }}>
            {t('label_jersey_numbers_load_error')}
          </Typography>
          <Button size="small" variant="soft" onClick={() => refreshJerseyNumbers()}>
            {t('label_jersey_numbers_retry')}
          </Button>
        </Stack>
      )}

      {open && (
        <JerseyNumberDialog
          value={chosen && !blocked ? value : null}
          board={board}
          loading={loading}
          error={error}
          workspaceName={workspaceName}
          noWorkspace={noWorkspace}
          onClose={() => setOpen(false)}
          onConfirm={(number) => {
            onChange(number);
            setOpen(false);
          }}
        />
      )}
    </Stack>
  );
}

// ----------------------------------------------------------------------

function JerseyNumberDialog({
  value,
  board,
  loading,
  error,
  workspaceName,
  noWorkspace,
  onClose,
  onConfirm,
}) {
  const { t } = useTranslation();
  const [selected, setSelected] = useState(value);
  const cells = jerseyGrid(board, selected);

  return (
    <Dialog open fullWidth maxWidth="sm" onClose={onClose}>
      <DialogTitle>{t('label_jersey_number_dialog_title')}</DialogTitle>

      <DialogContent>
        <Stack spacing={2}>
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            {t('label_jersey_number_dialog_body', { category: workspaceName || '' })}
          </Typography>

          <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1 }}>
            <Label variant="outlined">{t('label_jersey_legend_free')}</Label>
            <Label color="success">{t('label_jersey_legend_mine')}</Label>
            <Label color="default">{t('label_jersey_legend_blocked')}</Label>
          </Stack>

          {noWorkspace && <Alert severity="info">{t('label_jersey_needs_category')}</Alert>}

          {!noWorkspace && error && (
            <Alert
              severity="error"
              action={
                <Button color="inherit" size="small" onClick={() => refreshJerseyNumbers()}>
                  {t('label_jersey_numbers_retry')}
                </Button>
              }
            >
              {t('label_jersey_numbers_load_error')}
            </Alert>
          )}

          {loading && !board ? (
            <Box sx={{ py: 5, display: 'flex', justifyContent: 'center' }}>
              <CircularProgress size={28} />
            </Box>
          ) : (
            <Box
              role="group"
              aria-label={t('label_jersey_number_dialog_title')}
              sx={{
                display: 'grid',
                gap: 0.75,
                gridTemplateColumns: 'repeat(10, minmax(0, 1fr))',
              }}
            >
              {cells.map((cell) => (
                <Button
                  key={cell.number}
                  size="small"
                  disabled={!cell.selectable}
                  aria-pressed={cell.selected}
                  aria-label={t(jerseyStatusKey(cell.status), { number: cell.number })}
                  title={t(jerseyStatusKey(cell.status), { number: cell.number })}
                  variant={cell.selected || cell.status === 'mine' ? 'contained' : 'outlined'}
                  color={cell.status === 'mine' && !cell.selected ? 'success' : 'primary'}
                  onClick={() => setSelected(cell.number)}
                  sx={{
                    minWidth: 0,
                    px: 0,
                    height: 36,
                    typography: 'subtitle2',
                    ...(!cell.selectable && {
                      textDecoration: 'line-through',
                      bgcolor: (theme) => theme.palette.action.disabledBackground,
                    }),
                  }}
                >
                  {cell.number}
                </Button>
              ))}
            </Box>
          )}
        </Stack>
      </DialogContent>

      <DialogActions>
        <Button variant="soft" onClick={onClose}>
          {t('cancel')}
        </Button>
        <Button
          variant="contained"
          disabled={!isJerseyNumber(selected) || !cells[selected]?.selectable}
          onClick={() => onConfirm(selected)}
        >
          {t('label_jersey_number_confirm')}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
