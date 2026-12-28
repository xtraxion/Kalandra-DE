import { describe, expect, it } from "vitest";
import { RATE_LIMIT_POLICY_KEYS } from "@/web/price-check/trade/rate-limit-policies";
import { readMessages } from "./app-i18n";

describe("the names of the rate limit policies", () => {
  it("are keys of the English file", () => {
    const english = readMessages("en");
    const unknown = Object.values(RATE_LIMIT_POLICY_KEYS).filter(
      (key) => !english.has(key),
    );
    expect(unknown).toEqual([]);
  });

  it("have a German text", () => {
    const german = readMessages("de");
    const missing = Object.values(RATE_LIMIT_POLICY_KEYS).filter(
      (key) => !german.has(key),
    );
    expect(missing).toEqual([]);
  });

  it("name every policy of the trade site", () => {
    expect(Object.keys(RATE_LIMIT_POLICY_KEYS)).toEqual([
      "trade-search-request-limit",
      "trade-exchange-request-limit",
      "trade-fetch-request-limit",
    ]);
  });
});
