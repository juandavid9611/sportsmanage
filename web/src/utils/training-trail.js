// The way walked to a page of the planning area, for its breadcrumbs: [{ name, href }], without the page itself.

const pathOf = (href) => href.split('?')[0];
const indexOf = (trail, href) => trail.findIndex((crumb) => pathOf(crumb.href) === pathOf(href));

// Going on to `href` from `here`. A page already walked through is gone back to, so the trail never loops.
export function trailTo(trail, here, href) {
  const index = indexOf(trail, href);
  return index >= 0 ? trail.slice(0, index) : [...trail, here];
}

// Going back to `href`: the trail it had, or null when it was not on the way.
export function trailBack(trail, href) {
  const index = indexOf(trail, href);
  return index >= 0 ? trail.slice(0, index) : null;
}
