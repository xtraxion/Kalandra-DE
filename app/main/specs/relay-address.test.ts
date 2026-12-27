import { describe, expect, it } from "vitest";
import { isPrivateHost, parseRelayAddress } from "../../ipc/relay-address";

describe("isPrivateHost", () => {
  it.each([
    "192.168.111.24",
    "10.0.0.5",
    "172.16.4.4",
    "172.31.255.255",
    "127.0.0.1",
    "169.254.1.1",
    "100.64.0.1",
    "100.127.255.255",
    "relay.local",
    "relay.lan",
    "localhost",
    "::1",
    "[::1]",
    "fd00::1",
    "fe80::1",
  ])("counts %s as private", (host) => {
    expect(isPrivateHost(host)).toBe(true);
  });

  it.each([
    "93.238.64.113",
    "172.32.0.1",
    "192.169.0.1",
    "8.8.8.8",
    "relay.example.com",
    "100.63.0.1",
    "100.128.0.1",
    "2001:db8::1",
  ])("counts %s as public", (host) => {
    expect(isPrivateHost(host)).toBe(false);
  });
});

describe("parseRelayAddress", () => {
  it("reads a relay with TLS", () => {
    expect(parseRelayAddress("https://relay.example.com")).toEqual({
      url: "https://relay.example.com/relay",
      secure: true,
    });
  });

  it("keeps the port of the address", () => {
    expect(parseRelayAddress("https://relay.example.com:8443")).toEqual({
      url: "https://relay.example.com:8443/relay",
      secure: true,
    });
  });

  it("reads a relay in a private network without TLS", () => {
    expect(parseRelayAddress("http://192.168.111.24:8788")).toEqual({
      url: "http://192.168.111.24:8788/relay",
      secure: false,
    });
  });

  it("reads an address without a scheme as a relay in a private network", () => {
    expect(parseRelayAddress("192.168.111.24:8788")).toEqual({
      url: "http://192.168.111.24:8788/relay",
      secure: false,
    });
  });

  it("takes the token of the address out of the path", () => {
    expect(
      parseRelayAddress("https://relay.example.com/relay/a-token-1234"),
    ).toEqual({
      url: "https://relay.example.com/relay",
      secure: true,
      token: "a-token-1234",
    });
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
    ["https://relay.example.com/relay/tooshort"],
  ])("refuses %j", (address) => {
    expect(parseRelayAddress(address)).toBeUndefined();
  });
});
