import { describe, expect, it } from "vitest";
import {
  invalidRelayServer,
  relayServerAddresses,
} from "@/web/screen-reading/relay-servers";

describe("relayServerAddresses", () => {
  it.each([
    ["", []],
    ["\n\n", []],
    ["  ", []],
    ["https://relay.example.com", ["https://relay.example.com"]],
    [
      "https://one.example.com\nhttps://two.example.com",
      ["https://one.example.com", "https://two.example.com"],
    ],
    [
      "https://one.example.com\r\n  https://two.example.com  \n",
      ["https://one.example.com", "https://two.example.com"],
    ],
  ])("reads the addresses of %j", (settings, addresses) => {
    expect(relayServerAddresses(settings)).toEqual(addresses);
  });
});

describe("invalidRelayServer", () => {
  it.each([
    ["https://relay.example.com"],
    ["https://relay.example.com:8443"],
    ["https://relay.example.com/relay"],
    ["https://relay.example.com/relay/a-token-1234"],
    ["http://192.168.111.24:8788"],
    ["192.168.111.24:8788"],
    ["http://relay.local:8788"],
    ["https://one.example.com\nhttps://two.example.com"],
  ])("accepts %j", (settings) => {
    expect(invalidRelayServer(settings)).toBeUndefined();
  });

  it.each([
    ["http://relay.example.com"],
    ["relay.example.com"],
    ["not an address"],
    ["https://user:pass@relay.example.com"],
    ["https://relay.example.com?key=value"],
    ["https://relay.example.com#part"],
    ["ftp://relay.example.com"],
    ["https://relay.example.com/other"],
    ["https://relay.example.com/relay/a token"],
  ])("names the address of %j that it cannot use", (settings) => {
    expect(invalidRelayServer(settings)).toBe(settings);
  });

  it("names the first address of a list that it cannot use", () => {
    expect(
      invalidRelayServer(
        "https://relay.example.com\nhttp://second.example.com\nnonsense",
      ),
    ).toBe("http://second.example.com");
  });

  it("accepts a setting with no address", () => {
    expect(invalidRelayServer("")).toBeUndefined();
    expect(invalidRelayServer("\n  \n")).toBeUndefined();
  });
});
