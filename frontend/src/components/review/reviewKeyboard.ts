export function shortcutAllowed(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return true;
  }
  return !(
    target.isContentEditable ||
    ["INPUT", "SELECT", "TEXTAREA", "BUTTON"].includes(target.tagName)
  );
}

export function adjacentIndex(
  current: number,
  delta: number,
  length: number,
): number | null {
  if (length <= 0) {
    return null;
  }
  if (current < 0) {
    return delta > 0 ? 0 : length - 1;
  }
  return Math.min(length - 1, Math.max(0, current + delta));
}
