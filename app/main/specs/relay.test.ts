import type { OutgoingHttpHeaders } from "http";
import { describe, expect, it } from "vitest";
import {
  forwardRelay,
  relayEndpoint,
  type RelayRequest,
  type RelayResponse,
} from "../src/relay";

/** A request that holds the headers and the body the renderer sends. */
class FakeRequest implements RelayRequest {
  headers: Record<string, string>;
  method: string;

  constructor(headers: Record<string, string>, body = "", method = "GET") {
    this.headers = headers;
    this.method = method;
    this.body = body;
  }

  private readonly body: string;

  async *[Symbol.asyncIterator](): AsyncIterator<Buffer> {
    yield Buffer.from(this.body);
  }
}

/** A response that records what was written to it. */
class FakeResponse implements RelayResponse {
  status?: number;
  written?: Record<string, string>;
  body?: string;

  get headersSent(): boolean {
    return this.status !== undefined;
  }

  writeHead = (status: number, headers?: OutgoingHttpHeaders): unknown => {
    this.status = status;
    this.written = headers as Record<string, string>;
    return this;
  };

  end = (body?: string): unknown => {
    this.body = body ?? "";
    return this;
  };
}

describe("relayEndpoint", () => {
  it("returns undefined for empty settings", () => {
    expect(relayEndpoint("")).toBeUndefined();
    expect(relayEndpoint("   \n  ")).toBeUndefined();
  });

  it("returns the first address of a list", () => {
    expect(
      relayEndpoint("https://relay.one:8788\nhttps://relay.two:8788"),
    ).toBe("https://relay.one:8788");
  });

  it.each([
    ["http://relay.one:8788"],
    ["https://user:pass@relay.one:8788"],
    ["https://relay.one:8788?token=1"],
    ["https://relay.one:8788#part"],
    ["not a url"],
  ])("refuses the address %s", (address) => {
    expect(() => relayEndpoint(address)).toThrow();
  });

  it("refuses a list whose second address is invalid", () => {
    expect(() =>
      relayEndpoint("https://relay.one:8788\nhttp://relay.two:8788"),
    ).toThrow();
  });
});

describe("forwardRelay", () => {
  it("sends the request to the relay without the session's cookies", async () => {
    let sent = "";
    const request = new FakeRequest(
      {
        "accept": "application/json",
        "content-type": "application/json",
        "cookie": "POESESSID=secret",
        "authorization": "Bearer secret",
      },
      '{"query":{}}',
    );
    const response = new FakeResponse();
    await forwardRelay(
      "https://relay.one:8788/relay",
      "www.pathofexile.com",
      "/api/trade2/search/Standard",
      request,
      response,
      async (_endpoint, body) => {
        sent = body;
        return JSON.stringify({ status: 200, headers: {}, body: "{}" });
      },
    );
    const envelope = JSON.parse(sent) as {
      host: string;
      path: string;
      method: string;
      headers: Record<string, string>;
      body: string;
    };
    expect(envelope.host).toBe("www.pathofexile.com");
    expect(envelope.path).toBe("/api/trade2/search/Standard");
    expect(envelope.method).toBe("GET");
    expect(envelope.headers).toEqual({
      "accept": "application/json",
      "content-type": "application/json",
    });
    expect(Buffer.from(envelope.body, "base64").toString()).toBe(
      '{"query":{}}',
    );
    expect(response.status).toBe(200);
  });

  it("passes the rate limit headers and the body on", async () => {
    const response = new FakeResponse();
    await forwardRelay(
      "https://relay.one:8788/relay",
      "www.pathofexile.com",
      "/api/trade2/search/Standard",
      new FakeRequest({ accept: "application/json" }),
      response,
      async () =>
        JSON.stringify({
          status: 200,
          headers: {
            "x-rate-limit-rules": "Ip",
            "x-rate-limit-ip": "5:10:60",
            "retry-after": "30",
            "set-cookie": "POESESSID=secret",
          },
          body: '{"id":"abc"}',
        }),
    );
    expect(response.written).toEqual({
      "x-rate-limit-rules": "Ip",
      "x-rate-limit-ip": "5:10:60",
      "retry-after": "30",
    });
    expect(response.body).toBe('{"id":"abc"}');
  });

  it("answers 502 when the relay is unreachable", async () => {
    const response = new FakeResponse();
    await forwardRelay(
      "https://relay.one:8788/relay",
      "www.pathofexile.com",
      "/api/trade2/search/Standard",
      new FakeRequest({}),
      response,
      async () => {
        throw new Error("connection refused");
      },
    );
    expect(response.status).toBe(502);
  });

  it("answers 502 when the relay answers with something else", async () => {
    const response = new FakeResponse();
    await forwardRelay(
      "https://relay.one:8788/relay",
      "www.pathofexile.com",
      "/api/trade2/search/Standard",
      new FakeRequest({}),
      response,
      async () => "not json",
    );
    expect(response.status).toBe(502);
  });
});
