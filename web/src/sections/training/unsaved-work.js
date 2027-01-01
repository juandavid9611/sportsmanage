import { useEffect } from 'react';

import { toast } from 'src/components/snackbar';

// ----------------------------------------------------------------------
// Shared by the forms with a board: they are long, and losing a drawing hurts.

// Closing or reloading the page asks first, while `pending`.
export function useUnsavedWarning(pending) {
  useEffect(() => {
    if (!pending) return undefined;
    const warn = (event) => event.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [pending]);
}

// The button is far below the field that stops it from saving: says what is missing and goes there.
export function showFormErrors(errors) {
  const [name, error] = Object.entries(errors)[0];
  toast.error(error.message);
  const field = document.getElementsByName(name)[0];
  field?.scrollIntoView({ block: 'center' });
  field?.focus({ preventScroll: true });
}
