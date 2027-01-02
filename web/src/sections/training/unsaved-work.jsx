import { useTranslation } from 'react-i18next';
import { useRef, useState, useEffect, useContext } from 'react';
import { UNSAFE_NavigationContext as NavigationContext } from 'react-router-dom';

import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogTitle from '@mui/material/DialogTitle';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';

import { holdBack } from 'src/utils/back-guard';

import { toast } from 'src/components/snackbar';

// ----------------------------------------------------------------------
// Shared by the forms with a board: they are long, and losing a drawing hurts.

// Leaving the page asks first, while `pending`: links, the side menu, the back button, closing and reloading.
// The app does not use a data router, so `useBlocker` is not available: the navigator itself is held.
// `dialog` goes in the form; `leave(action)` is for what already saved and has nothing to ask.
export function useUnsavedWarning(pending) {
  const { t } = useTranslation();
  const { navigator } = useContext(NavigationContext);
  const [next, setNext] = useState(null);
  const allowed = useRef(false);

  useEffect(() => {
    if (!pending) return undefined;
    const { push, replace } = navigator;
    const ask = (go) => setNext({ go });
    const hold =
      (go) =>
      (...args) =>
        allowed.current ? go(...args) : ask(() => go(...args));
    navigator.push = hold(push);
    navigator.replace = hold(replace);

    // The browser has already moved when it tells: go back to the form, and ask there.
    const index = window.history.state?.idx;
    let returning = false;
    const handlePop = (event) => {
      if (allowed.current) return;
      const moved = (event.state?.idx ?? NaN) - index;
      if (!returning && !moved) return;
      event.stopImmediatePropagation();
      if (returning) {
        returning = false;
        return;
      }
      returning = true;
      window.history.go(-moved);
      ask(() => window.history.go(moved));
    };
    const warn = (event) => event.preventDefault();
    const release = holdBack(handlePop);
    window.addEventListener('beforeunload', warn);
    return () => {
      navigator.push = push;
      navigator.replace = replace;
      release();
      window.removeEventListener('beforeunload', warn);
    };
  }, [navigator, pending]);

  const leave = (action) => {
    allowed.current = true;
    action();
  };

  const dialog = (
    <Dialog fullWidth maxWidth="xs" open={!!next} onClose={() => setNext(null)}>
      <DialogTitle sx={{ pb: 2 }}>{t('training_unsaved_title')}</DialogTitle>
      <DialogContent sx={{ typography: 'body2' }}>{t('training_unsaved_text')}</DialogContent>
      <DialogActions>
        <Button variant="soft" color="error" onClick={() => leave(next.go)}>
          {t('training_unsaved_leave')}
        </Button>
        <Button autoFocus variant="contained" onClick={() => setNext(null)}>
          {t('training_unsaved_stay')}
        </Button>
      </DialogActions>
    </Dialog>
  );

  return { dialog, leave };
}

// The button is far below the field that stops it from saving: says what is missing and goes there.
export function showFormErrors(errors) {
  const [name, error] = Object.entries(errors)[0];
  toast.error(error.message);
  const field = document.getElementsByName(name)[0];
  field?.scrollIntoView({ block: 'center' });
  field?.focus({ preventScroll: true });
}
