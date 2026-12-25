import { describe, expect, it } from "vitest";
import {
  EXPEDITION_OCR_LANGUAGES,
  ocrLanguage,
  readsExpeditionPanel,
} from "../../ipc/text-reading";

describe("ocrLanguage", () => {
  it.each([
    ["en", "en-US"],
    ["de", "de-DE"],
  ])("gives the Windows tag of %s", (language, tag) => {
    expect(ocrLanguage(language)).toBe(tag);
  });

  it("gives the English tag for a language that has none", () => {
    expect(ocrLanguage("ru")).toBe("en-US");
    expect(ocrLanguage("")).toBe("en-US");
  });
});

describe("readsExpeditionPanel", () => {
  it.each(["en", "de"])("lets %s read the panel", (language) => {
    expect(readsExpeditionPanel(language)).toBe(true);
  });

  it.each(["ru", "fr", "ja", ""])(
    "keeps %s from reading the panel",
    (language) => {
      expect(readsExpeditionPanel(language)).toBe(false);
    },
  );
});

describe("EXPEDITION_OCR_LANGUAGES", () => {
  it("names a Windows tag for each language that reads the panel", () => {
    for (const [language, tag] of Object.entries(EXPEDITION_OCR_LANGUAGES)) {
      expect(tag).toMatch(/^[a-z]{2}-[A-Z]{2}$/);
      expect(ocrLanguage(language)).toBe(tag);
    }
  });
});
