import type { AddressInfo } from "net";
import type { HostConfig } from "../../ipc/types";
import type { RelaySettings } from "../src/proxy";
import {
  afterAll,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";

const electron = vi.hoisted(() => ({ forwarded: [] as string[] }));
const https = vi.hoisted(() => ({
  sent: [] as string[],
  failing: "" as string,
}));

// net.request answers every request with the options it was given, in place of the remote host
vi.mock("electron", async () => {
  const { Readable: ReadableStream, Writable: WritableStream } = await import(
    "node:stream"
  );
  return {
    app: { userAgentFallback: "Browser/1 kalandra-main/1.0" },
    session: {
      defaultSession: {
        webRequest: { onHeadersReceived: () => undefined },
      },
    },
    net: {
      request: (options: { url: string }) => {
        electron.forwarded.push(options.url);
        const request = new WritableStream({
          write: (_chunk: Buffer, _encoding, done) => {
            done();
          },
        });
        request.on("finish", () => {
          const head = { statusCode: 200, statusMessage: "OK", headers: {} };
          const response = Object.assign(
            ReadableStream.from([JSON.stringify({ url: options.url })]),
            head,
          );
          request.emit("response", response);
        });
        return request;
      },
    },
  };
});

// The relay answers over https; the test stands in for it
vi.mock("https", async () => {
  const { Readable: ReadableStream, Writable: WritableStream } = await import(
    "node:stream"
  );
  return {
    request: (
      endpoint: string,
      options: { method: string; headers: Record<string, string> },
      done: (response: unknown) => void,
    ) => {
      let body = "";
      const outgoing = new WritableStream({
        write: (chunk: Buffer, _encoding, next) => {
          body += chunk.toString("utf-8");
          next();
        },
      });
      outgoing.on("finish", () => {
        https.sent.push(body);
        if (https.failing === endpoint) {
          outgoing.emit("error", new Error("Relay unreachable"));
          return;
        }
        const head = { statusCode: 200, headers: {} };
        done(
          Object.assign(
            ReadableStream.from([
              Buffer.from(
                JSON.stringify({
                  status: 200,
                  headers: { "x-rate-limit-rules": "Ip" },
                  body: '{"id":"from-the-relay"}',
                }),
              ),
            ]),
            head,
          ),
        );
      });
      return outgoing;
    },
  };
});

const { HttpProxy } = await import("../src/proxy");
const { Logger } = await import("../src/RemoteLogger");
const { httpRoutes, server } = await import("../src/server");
const { get } = await import("./request");

const logger = new Logger({
  onEventAnyClient: () => undefined,
  sendEventTo: () => undefined,
});

/** The events the proxy reads the relay setting from. */
class FakeEvents implements RelaySettings {
  private listener?: (config: HostConfig) => void;

  onEventAnyClient: RelaySettings["onEventAnyClient"] = (_name, listener) => {
    this.listener = listener;
  };

  setRelayServers(relayServers: string) {
    const config: HostConfig = {
      shortcuts: [],
      controllerActions: [],
      restoreClipboard: false,
      clientLog: null,
      stashScroll: false,
      overlayKey: "",
      logKeys: false,
      windowTitle: "",
      readClientLog: false,
      logItems: false,
      libraryOutputPath: null,
      initialDelay: 0,
      alwaysShowOverlay: false,
      hideOverlayOnBlur: false,
      stashCapture: false,
      expeditionPrices: false,
      language: "en",
      relayServers,
    };
    this.listener?.(config);
  }
}

let port = 0;
const events = new FakeEvents();

beforeAll(async () => {
  // eslint-disable-next-line no-new -- the proxy adds its route to the emitter it receives
  new HttpProxy(httpRoutes, logger, events);
  await new Promise<void>((resolve) => {
    server.listen(0, "127.0.0.1", resolve);
  });
  port = (server.address() as AddressInfo).port;
});

beforeEach(() => {
  electron.forwarded.length = 0;
  https.sent.length = 0;
  https.failing = "";
  events.setRelayServers("");
});

afterAll(() => {
  server.close();
});

const PROXY_HEADER = "x-kalandra-proxy";
const searchPath = "/proxy/www.pathofexile.com/api/trade2/search/Standard";

describe("the /proxy route with a relay", () => {
  it("sends a trade request to the relay when one is set", async () => {
    events.setRelayServers("https://relay.one:8788/relay");
    const reply = await get(port, searchPath, { [PROXY_HEADER]: "1" });
    expect(reply.status).toBe(200);
    expect(reply.body).toBe('{"id":"from-the-relay"}');
    expect(electron.forwarded).toEqual([]);
    expect(https.sent).toHaveLength(1);
    const envelope = JSON.parse(https.sent[0]) as {
      host: string;
      path: string;
    };
    expect(envelope.host).toBe("www.pathofexile.com");
    expect(envelope.path).toBe("/api/trade2/search/Standard");
  });

  it("sends the request to the trade site when no relay is set", async () => {
    const reply = await get(port, searchPath, { [PROXY_HEADER]: "1" });
    expect(reply.status).toBe(200);
    expect(electron.forwarded).toEqual([
      "https://www.pathofexile.com/api/trade2/search/Standard",
    ]);
    expect(https.sent).toEqual([]);
  });

  it("keeps other paths on the direct route", async () => {
    events.setRelayServers("https://relay.one:8788/relay");
    const reply = await get(port, "/proxy/www.pathofexile.com/api/leagues", {
      [PROXY_HEADER]: "1",
    });
    expect(reply.status).toBe(200);
    expect(electron.forwarded).toEqual([
      "https://www.pathofexile.com/api/leagues",
    ]);
    expect(https.sent).toEqual([]);
  });

  it("answers 502 when the relay address is invalid", async () => {
    events.setRelayServers("http://relay.one:8788/relay");
    const reply = await get(port, searchPath, { [PROXY_HEADER]: "1" });
    expect(reply.status).toBe(502);
    expect(electron.forwarded).toEqual([]);
  });

  it("uses the second relay when the first one gives no answer", async () => {
    events.setRelayServers("https://relay.one:8788\nhttps://relay.two:8788");
    https.failing = "https://relay.one:8788/relay";
    const reply = await get(port, searchPath, { [PROXY_HEADER]: "1" });
    expect(reply.status).toBe(200);
    expect(reply.body).toBe('{"id":"from-the-relay"}');
    expect(https.sent).toHaveLength(2);
    expect(electron.forwarded).toEqual([]);
  });

  it("answers 502 when no relay gives an answer", async () => {
    events.setRelayServers("https://relay.one:8788");
    https.failing = "https://relay.one:8788/relay";
    const reply = await get(port, searchPath, { [PROXY_HEADER]: "1" });
    expect(reply.status).toBe(502);
    expect(electron.forwarded).toEqual([]);
  });
});
