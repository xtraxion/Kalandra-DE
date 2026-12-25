/** A line of recognized text, with its place in pixels of the image. */
export interface TextLine {
  text: string;
  top: number;
  bottom: number;
}

export type TextReading = { lines: TextLine[] } | { error: string };

/**
 * The Windows language tag of the text recognition for each app language whose Expedition panel can be read.
 */
export const EXPEDITION_OCR_LANGUAGES: Record<string, string> = {
  en: "en-US",
  de: "de-DE",
};

/**
 * Returns the Windows language tag of the text recognition for an app language. A language that has no tag of its
 * own is read in English, so the reading of the panel stays as it was.
 */
export function ocrLanguage(language: string): string {
  return EXPEDITION_OCR_LANGUAGES[language] ?? EXPEDITION_OCR_LANGUAGES.en;
}

/** Returns whether the Expedition panel can be read in an app language. */
export function readsExpeditionPanel(language: string): boolean {
  return language in EXPEDITION_OCR_LANGUAGES;
}

/** Asks main to read the text of a PNG image, in base64; the answer has the same `id`. */
export interface IpcReadText {
  name: "OVERLAY->MAIN::read-text";
  payload: { id: number; image: string };
}

export interface IpcTextRead {
  name: "MAIN->OVERLAY::text-read";
  payload: { id: number; result: TextReading };
}
