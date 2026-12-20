import { describe, expect, it } from "vitest";

import { adjacentIndex, shortcutAllowed } from "./reviewKeyboard";

describe("review keyboard helpers", () => {
  it("ignores shortcuts in inputs buttons and contenteditable", () => {
    expect(shortcutAllowed(document.createElement("input"))).toBe(false);
    expect(shortcutAllowed(document.createElement("button"))).toBe(false);
    const editable = document.createElement("div");
    editable.contentEditable = "true";
    Object.defineProperty(editable, "isContentEditable", { value: true });
    expect(shortcutAllowed(editable)).toBe(false);
    expect(shortcutAllowed(document.body)).toBe(true);
  });

  it("navigates adjacently and wraps the first selection", () => {
    expect(adjacentIndex(-1, 1, 3)).toBe(0);
    expect(adjacentIndex(0, 1, 3)).toBe(1);
    expect(adjacentIndex(2, 1, 3)).toBe(2);
    expect(adjacentIndex(0, -1, 3)).toBe(0);
  });
});
