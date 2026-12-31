import { describe, expect, it } from "vitest";

import { masteryTone, masteryToneClass } from "./masteryTone";

describe("masteryTone", () => {
  it("低于 40% 归为待加强", () => {
    expect(masteryTone(0)).toBe("low");
    expect(masteryTone(0.18)).toBe("low");
    expect(masteryTone(0.39)).toBe("low");
  });

  it("40% 到 59% 归为发展中", () => {
    expect(masteryTone(0.4)).toBe("mid");
    expect(masteryTone(0.52)).toBe("mid");
    expect(masteryTone(0.59)).toBe("mid");
  });

  it("60% 及以上归为已掌握", () => {
    expect(masteryTone(0.6)).toBe("high");
    expect(masteryTone(0.85)).toBe("high");
    expect(masteryTone(1)).toBe("high");
  });

  it("非有限数值回退到待加强，避免样式类缺失", () => {
    expect(masteryTone(Number.NaN)).toBe("low");
    expect(masteryTone(Number.POSITIVE_INFINITY)).toBe("low");
  });

  it("生成稳定的语义色调类名", () => {
    expect(masteryToneClass(0.2)).toBe("mastery-tone--low");
    expect(masteryToneClass(0.5)).toBe("mastery-tone--mid");
    expect(masteryToneClass(0.7)).toBe("mastery-tone--high");
  });
});
