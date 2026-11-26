// A parent nav item is active when the current page is one of its children's pages, even when the child
// paths do not share the parent's prefix (Entrenamiento = /dashboard/attendance, its child Sesiones de
// entrenamiento = /dashboard/training-sessions). Used next to `useActiveLink` by the vertical, mini and
// horizontal nav lists (the mobile drawer renders the vertical one). Pure, `node --test`.

const clean = (path) => {
  const noQuery = String(path || '').split('?')[0];
  return noQuery.length > 1 && noQuery.endsWith('/') ? noQuery.slice(0, -1) : noQuery;
};

const isLocal = (path) => !!path && !path.startsWith('#') && !/^https?:\/\//.test(path);

// Same page or a page below it (`/dashboard/training-sessions/123/edit`), on a segment boundary.
export function pathMatches(itemPath, pathname) {
  if (!isLocal(itemPath)) return false;
  const item = clean(itemPath);
  const current = clean(pathname);
  return current === item || current.startsWith(`${item}/`);
}

export function isChildPathActive(children, pathname) {
  return (children || []).some(
    (child) => pathMatches(child.path, pathname) || isChildPathActive(child.children, pathname)
  );
}
