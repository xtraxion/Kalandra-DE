import { beforeAll, describe, expect, it } from "vitest";
import { setupTests } from "@specs/vitest.setup";
import { CLIENT_STRINGS, init } from "@/assets/data";
import {
  parseReward,
  type RewardIndex,
} from "@/web/expedition-prices/reward-names";
import {
  gameDataIndex,
  rewardQuery,
  rewardValue,
} from "@/web/expedition-prices/reward-price";

let index: RewardIndex;
beforeAll(async () => {
  setupTests();
  await init("de");
  index = gameDataIndex();
});

function parse(line: string) {
  return parseReward(line, CLIENT_STRINGS.EXPEDITION_REWARD);
}

describe("German reward data", () => {
  it.each([
    ["1x Göttliche Sphäre", { ns: "ITEM", name: "Divine Orb" }],
    ["1x Rune des Ruhmes", { ns: "ITEM", name: "Rune of Renown" }],
    [
      "1x Thaumaturgisches Flussmittel (Stufe 16)",
      { ns: "ITEM", name: "Thaumaturgic Flux (Level 16)" },
    ],
  ])("maps %s to the English price key", (line, expected) => {
    expect(rewardQuery(index, parse(line))).toEqual(expected);
  });

  it.each(["1x Benommenheit", "1x Schmiedehammer"])(
    "does not price ambiguous %s",
    (line) => {
      expect(rewardQuery(index, parse(line))).toBeNull();
    },
  );

  it("prices a unique with its base", () => {
    expect(rewardQuery(index, parse("1x Ab Aeterno"))).toEqual({
      ns: "UNIQUE",
      name: "Ab Aeterno",
      variant: "Grand Cuisses",
    });
  });

  it("reads a German level before a gem name", () => {
    const reward = parse("Stufe 20: Klingenregen");
    expect(reward.level).toBe(20);
    expect(rewardQuery(index, reward)).toEqual({
      ns: "GEM",
      name: "Rain of Blades",
    });
  });

  it("parses a dot-grouped quantity and uses it in the value", () => {
    const reward = parse("1.000x Göttliche Sphäre");
    expect(reward.quantity).toBe(1000);
    expect(rewardValue(index, reward, () => 1)).toEqual({
      value: 1000,
      each: false,
    });
  });
});
