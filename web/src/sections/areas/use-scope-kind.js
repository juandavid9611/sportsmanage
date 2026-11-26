import { useState, useEffect } from 'react';

// ----------------------------------------------------------------------
// Last scope kind the server answered with ('self' | 'workspace' | 'account'). Kept across requests so
// the category filter does not disappear while a narrowed request loads or fails.

export function useScopeKind(...responses) {
  const kind = responses.find((response) => response?.scope?.kind)?.scope?.kind || null;
  const [known, setKnown] = useState(kind);

  useEffect(() => {
    if (kind) setKnown(kind);
  }, [kind]);

  return kind || known;
}
