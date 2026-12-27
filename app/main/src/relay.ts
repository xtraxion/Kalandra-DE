import { request as httpRequest } from "http";
import { request as httpsRequest } from "https";
import type { IncomingHttpHeaders, OutgoingHttpHeaders } from "http";
import { parseRelayAddress } from "../../ipc/relay-address";

const MAX_BODY = 2 * 1024 * 1024;

/** The parts of the request the relay reads. */
export interface RelayRequest extends AsyncIterable<Buffer> {
  headers: IncomingHttpHeaders;
  method?: string | undefined;
  /** Ends the request, so that the answer does not wait for a body that is too large. */
  destroy?: (() => void) | undefined;
}

/** The parts of the response the relay writes. */
export interface RelayResponse {
  headersSent: boolean;
  writeHead: (status: number, headers?: OutgoingHttpHeaders) => unknown;
  end: (body?: string) => unknown;
}

/** Sends the envelope to the relay and returns its answer. */
export type RelayTransport = (
  endpoint: string,
  body: string,
  token: string | undefined,
) => Promise<string>;

/** A relay server to use. */
export interface RelayTarget {
  /** The address of the relay. */
  url: string;
  /** The token the relay asks for, if the address holds one. */
  token?: string;
}

/** The request the relay forwards, without the session's credentials. */
export interface RelayPayload {
  host: string;
  path: string;
  method: string | undefined;
  headers: Record<string, string>;
  body: string;
}

/** Sends the envelope to the relay over the network and returns its answer. */
export const networkTransport: RelayTransport = async (endpoint, body, token) =>
  await new Promise<string>((resolve, reject) => {
    const url = new URL(endpoint);
    const send = url.protocol === "http:" ? httpRequest : httpsRequest;
    const headers: Record<string, string> = {
      "content-type": "application/json",
      "content-length": String(Buffer.byteLength(body)),
    };
    if (token) headers["x-relay-token"] = token;
    const outgoing = send(
      endpoint,
      { method: "POST", headers, timeout: 35000 },
      (incoming) => {
        if (
          !incoming.statusCode ||
          incoming.statusCode < 200 ||
          incoming.statusCode > 599
        ) {
          incoming.resume();
          reject(new Error("Relay failed"));
          return;
        }
        const parts: Buffer[] = [];
        let count = 0;
        incoming.on("data", (part: Buffer) => {
          count += part.length;
          if (count > MAX_BODY * 2) {
            outgoing.destroy(new Error("Relay response too large"));
            incoming.destroy();
          } else parts.push(part);
        });
        incoming.on("end", () => {
          resolve(Buffer.concat(parts).toString("utf8"));
        });
        incoming.on("error", reject);
      },
    );
    outgoing.on("timeout", () => outgoing.destroy(new Error("Relay timeout")));
    outgoing.on("error", reject);
    outgoing.end(body);
  });

/** The relays of the setting, in the order they stand in it; the lines the app cannot use are left out. */
export function relayTargets(settings: string): RelayTarget[] {
  const targets: RelayTarget[] = [];
  for (const line of settings.split(/\r?\n/)) {
    const text = line.trim();
    if (!text) continue;
    const address = parseRelayAddress(text);
    if (!address) continue;
    targets.push(
      address.token
        ? { url: address.url, token: address.token }
        : { url: address.url },
    );
  }
  return targets;
}

/** Reads the request of the renderer, without the session's credentials. */
export async function readRelayPayload(
  host: string,
  path: string,
  req: RelayRequest,
): Promise<RelayPayload | undefined> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of req) {
    const bytes = Buffer.from(chunk as Uint8Array);
    size += bytes.length;
    if (size > MAX_BODY) {
      // The rest of the body stays in the socket, so the request must end here
      req.destroy?.();
      return undefined;
    }
    chunks.push(bytes);
  }
  const headers: Record<string, string> = {};
  for (const key of ["accept", "content-type"]) {
    const value = req.headers[key];
    if (typeof value === "string") headers[key] = value;
  }
  return {
    host,
    path,
    method: req.method,
    headers,
    body: Buffer.concat(chunks).toString("base64"),
  };
}

/** Sends the request to one relay; returns false when the relay gave no usable answer. */
export async function forwardRelay(
  target: RelayTarget,
  payload: RelayPayload,
  res: RelayResponse,
  transport: RelayTransport = networkTransport,
): Promise<boolean> {
  let result: string;
  try {
    result = await transport(target.url, JSON.stringify(payload), target.token);
  } catch {
    return false;
  }
  let envelope: unknown;
  try {
    envelope = JSON.parse(result);
  } catch {
    return false;
  }
  if (
    !envelope ||
    typeof envelope !== "object" ||
    !("status" in envelope) ||
    !("headers" in envelope) ||
    !("body" in envelope)
  )
    return false;
  const { status, headers: responseHeaders, body: responseBody } = envelope;
  if (
    typeof status !== "number" ||
    !Number.isInteger(status) ||
    status < 200 ||
    status > 599 ||
    typeof responseBody !== "string" ||
    Buffer.byteLength(responseBody) > MAX_BODY ||
    !responseHeaders ||
    typeof responseHeaders !== "object" ||
    Array.isArray(responseHeaders)
  )
    return false;
  const safeHeaders: Record<string, string> = {};
  for (const [key, value] of Object.entries(responseHeaders)) {
    const name = key.toLowerCase();
    if (
      (/^x-rate-limit(?:-[a-z0-9]+)*$/.test(name) || name === "retry-after") &&
      typeof value === "string" &&
      !/[\r\n]/.test(value)
    ) {
      safeHeaders[key] = value;
    }
  }
  res.writeHead(status, safeHeaders);
  res.end(
    status === 204 || status === 205 || status === 304 ? "" : responseBody,
  );
  return true;
}

/** Sends the request to the first relay that answers. */
export async function forwardThroughRelays(
  targets: RelayTarget[],
  payload: RelayPayload,
  res: RelayResponse,
  transport: RelayTransport = networkTransport,
): Promise<boolean> {
  for (const target of targets) {
    if (await forwardRelay(target, payload, res, transport)) return true;
  }
  return false;
}
