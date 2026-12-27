import { describe, expect, it } from "vitest";
import { readMessages } from "./app-i18n";

describe("German translations", () => {
  it("covers every English key", () => {
    const german = readMessages("de");
    const missing = [...readMessages("en").keys()].filter(
      (key) => !german.has(key),
    );
    expect(missing).toEqual([]);
  });

  it("contains no empty texts", () => {
    const empty = [...readMessages("de")]
      .filter(([, text]) => text.trim() === "")
      .map(([key]) => key);
    expect(empty).toEqual([]);
  });
});
