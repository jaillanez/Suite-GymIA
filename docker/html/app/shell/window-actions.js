export function registerWindowActions(actions) {
  Object.entries(actions).forEach(([name, handler]) => {
    window[name] = handler;
  });
}
