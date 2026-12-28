import { describe, expect, it } from "vitest";
import { forwardThroughRelays, type RelayResponse } from "../src/relay";

const payload = {
  host: "www.pathofexile.com",
  path: "/api/trade2/search/Standard",
  method: "POST",
  headers: {},
  body: "",
};

describe("relay response boundaries", () => {
  it.each([204, 205, 304])(
    "omits the body for status %s without trying another relay",
    async (status) => {
      const bodies: Array<string | undefined> = [];
      let calls = 0;
      const response: RelayResponse = {
        headersSent: false,
        writeHead: () => undefined,
        end: (body) => bodies.push(body),
      };
      expect(
        await forwardThroughRelays(
          [
            { url: "https://first.example/relay" },
            { url: "https://second.example/relay" },
          ],
          payload,
          response,
          async () => {
            calls++;
            return JSON.stringify({ status, headers: {}, body: "not allowed" });
          },
        ),
      ).toBe(true);
      expect(calls).toBe(1);
      expect(bodies).toEqual([""]);
    },
  );

  it("keeps a valid 429 and rejects malformed header names", async () => {
    let calls = 0;
    const response: RelayResponse = {
      headersSent: false,
      writeHead: (status, headers) => {
        expect(status).toBe(429);
        expect(headers).toEqual({
          "retry-after": "60",
          "x-rate-limit-ip-state": "5:10:60",
        });
      },
      end: (body) => {
        expect(body).toBe("limited");
      },
    };
    expect(
      await forwardThroughRelays(
        [
          { url: "https://first.example/relay" },
          { url: "https://second.example/relay" },
        ],
        payload,
        response,
        async () => {
          calls++;
          return JSON.stringify({
            status: 429,
            headers: {
              "retry-after": "60",
              "x-rate-limit-ip-state": "5:10:60",
              "x-rate-limit\r\nbad": "value",
              "x-rate-limit-bad": "value\r\nInjected: yes",
            },
            body: "limited",
          });
        },
      ),
    ).toBe(true);
    expect(calls).toBe(1);
  });
});
