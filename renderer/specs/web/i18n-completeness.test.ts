import { describe, expect, it } from "vitest";
import { readMessages } from "./app-i18n";

// The languages that this fork keeps whole. The other translations still fall back to English.
const COMPLETE = ["de"];

describe("the files of the languages that are whole", () => {
  it.each(COMPLETE)(
    "have a text for every key of the English file in %s",
    (lang) => {
      const english = readMessages("en");
      const translated = readMessages(lang);
      const missing = [...english.keys()].filter((key) => !translated.has(key));
      expect(missing).toEqual([]);
    },
  );

  it.each(COMPLETE)("have no empty text in %s", (lang) => {
    const empty = [...readMessages(lang)]
      .filter(([, text]) => text.trim() === "")
      .map(([key]) => key);
    expect(empty).toEqual([]);
  });
});
