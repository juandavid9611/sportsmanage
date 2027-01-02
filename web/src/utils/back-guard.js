// The browser tells the listeners of `popstate` in the order they were added. This one is added when the app starts,
// before the router's: only so can a form hold the back button before its page is gone. Imported from main.jsx.
let holder = null;

window.addEventListener('popstate', (event) => holder?.(event));

// `handler(event)` may stop it with `event.stopImmediatePropagation()`. Answers how to let go.
export function holdBack(handler) {
  holder = handler;
  return () => {
    if (holder === handler) holder = null;
  };
}
