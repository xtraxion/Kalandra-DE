import type { OutgoingHttpHeaders } from "http";
import { describe, expect, it } from "vitest";
import {
  forwardRelay,
  forwardThroughRelays,
  readRelayPayload,
  relayTargets,
  type RelayPayload,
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

const PAYLOAD: RelayPayload = {
  host: "www.pathofexile.com",
  path: "/api/trade2/search/Standard",
  method: "GET",
  headers: {},
  body: "",
};

describe("relayTargets", () => {
  it("returns nothing for empty settings", () => {
    expect(relayTargets("")).toEqual([]);
    expect(relayTargets("   \n  ")).toEqual([]);
  });

  it("returns every address of the setting in its order", () => {
    expect(
      relayTargets(
        "https://relay.one:8788\nhttp://192.168.111.24:8788\nhttps://relay.two:8788",
      ),
    ).toEqual([
      { url: "https://relay.one:8788/relay" },
      { url: "http://192.168.111.24:8788/relay" },
      { url: "https://relay.two:8788/relay" },
    ]);
  });

  it("takes the token of an address out of the path", () => {
    expect(relayTargets("https://relay.one:8788/relay/a-token-1234")).toEqual([
      { url: "https://relay.one:8788/relay", token: "a-token-1234" },
    ]);
  });

  it.each([
    ["http://relay.one:8788"],
    ["https://user:pass@relay.one:8788"],
    ["https://relay.one:8788?token=1"],
    ["https://relay.one:8788#part"],
    ["not a url"],
  ])("leaves the address %s out", (address) => {
    expect(relayTargets(address)).toEqual([]);
  });

  it("uses the lines it can use and leaves the others out", () => {
    expect(
      relayTargets(
        "https://relay.one:8788\nnot a url\nhttps://relay.two:8788",
      ),
    ).toEqual([
      { url: "https://relay.one:8788/relay" },
      { url: "https://relay.two:8788/relay" },
    ]);
  });
});

describe("readRelayPayload", () => {
  it("leaves the session's cookies out of the request", async () => {
    const payload = await readRelayPayload(
      "www.pathofexile.com",
      "/api/trade2/search/Standard",
      new FakeRequest(
        {
          "accept": "application/json",
          "content-type": "application/json",
          "cookie": "POESESSID=secret",
          "authorization": "Bearer secret",
        },
        '{"query":{}}',
        "POST",
      ),
    );
    expect(payload).toEqual({
      host: "www.pathofexile.com",
      path: "/api/trade2/search/Standard",
      method: "POST",
      headers: {
        "accept": "application/json",
        "content-type": "application/json",
      },
      body: Buffer.from('{"query":{}}').toString("base64"),
    });
  });
});

describe("forwardRelay", () => {
  it("sends the request to the relay and writes its answer", async () => {
    let sent = "";
    let token: string | undefined;
    const response = new FakeResponse();
    const answered = await forwardRelay(
      { url: "https://relay.one:8788/relay", token: "a-token-1234" },
      PAYLOAD,
      response,
      async (_endpoint, body, given) => {
        sent = body;
        token = given;
        return JSON.stringify({ status: 200, headers: {}, body: "{}" });
      },
    );
    expect(answered).toBe(true);
    expect(token).toBe("a-token-1234");
    expect(JSON.parse(sent)).toEqual(PAYLOAD);
    expect(response.status).toBe(200);
  });

  it("passes the rate limit headers and the body on", async () => {
    const response = new FakeResponse();
    await forwardRelay(
      { url: "https://relay.one:8788/relay" },
      PAYLOAD,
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

  it("gives no answer when the relay is unreachable", async () => {
    const response = new FakeResponse();
    const answered = await forwardRelay(
      { url: "https://relay.one:8788/relay" },
      PAYLOAD,
      response,
      async () => {
        throw new Error("connection refused");
      },
    );
    expect(answered).toBe(false);
    expect(response.status).toBeUndefined();
  });

  it("gives no answer when the relay answers with something else", async () => {
    const response = new FakeResponse();
    const answered = await forwardRelay(
      { url: "https://relay.one:8788/relay" },
      PAYLOAD,
      response,
      async () => "not json",
    );
    expect(answered).toBe(false);
    expect(response.status).toBeUndefined();
  });
});

describe("forwardThroughRelays", () => {
  it("uses the first relay that answers", async () => {
    const tried: string[] = [];
    const response = new FakeResponse();
    const answered = await forwardThroughRelays(
      [
        { url: "https://relay.one:8788/relay" },
        { url: "https://relay.two:8788/relay" },
      ],
      PAYLOAD,
      response,
      async (endpoint) => {
        tried.push(endpoint);
        if (endpoint.includes("relay.one")) throw new Error("unreachable");
        return JSON.stringify({ status: 200, headers: {}, body: '{"id":"b"}' });
      },
    );
    expect(answered).toBe(true);
    expect(tried).toEqual([
      "https://relay.one:8788/relay",
      "https://relay.two:8788/relay",
    ]);
    expect(response.body).toBe('{"id":"b"}');
  });

  it("gives no answer when every relay fails", async () => {
    const response = new FakeResponse();
    const answered = await forwardThroughRelays(
      [{ url: "https://relay.one:8788/relay" }],
      PAYLOAD,
      response,
      async () => {
        throw new Error("unreachable");
      },
    );
    expect(answered).toBe(false);
    expect(response.status).toBeUndefined();
  });
});
