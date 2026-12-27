import { request } from "https";
import type { IncomingHttpHeaders, OutgoingHttpHeaders } from "http";

const MAX_BODY = 2 * 1024 * 1024;

/** The parts of the request the relay reads. */
export interface RelayRequest extends AsyncIterable<Buffer> {
  headers: IncomingHttpHeaders;
  method?: string | undefined;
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
) => Promise<string>;

/** Empty settings disable relaying; any invalid entry fails closed. */
export function relayEndpoint(settings: string): string | undefined {
  const lines = settings
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  if (!lines.length) return undefined;
  for (const line of lines) {
    const url = URL.parse(line);
    if (
      !url ||
      url.protocol !== "https:" ||
      url.username ||
      url.password ||
      url.search ||
      url.hash
    ) {
      throw new Error("Invalid relay URL");
    }
  }
  return lines[0];
}

/** Sends the envelope to the relay over https and returns the answer. */
export const httpsTransport: RelayTransport = async (endpoint, body) =>
  await new Promise<string>((resolve, reject) => {
    const outgoing = request(
      endpoint,
      {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "content-length": Buffer.byteLength(body),
        },
        timeout: 35000,
      },
      (incoming) => {
        if (incoming.statusCode !== 200) {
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

/** Forward a bounded trade API request without forwarding browser credentials. */
export async function forwardRelay(
  endpoint: string,
  host: string,
  path: string,
  req: RelayRequest,
  res: RelayResponse,
  transport: RelayTransport = httpsTransport,
): Promise<void> {
  try {
    const chunks: Buffer[] = [];
    let size = 0;
    for await (const chunk of req) {
      const bytes = Buffer.from(chunk as Uint8Array);
      size += bytes.length;
      if (size > MAX_BODY) throw new Error("Request too large");
      chunks.push(bytes);
    }
    const headers: Record<string, string> = {};
    for (const key of ["accept", "content-type"]) {
      const value = req.headers[key];
      if (typeof value === "string") headers[key] = value;
    }
    const body = JSON.stringify({
      host,
      path,
      method: req.method,
      headers,
      body: Buffer.concat(chunks).toString("base64"),
    });
    const result = await transport(endpoint, body);
    const envelope: unknown = JSON.parse(result);
    if (
      !envelope ||
      typeof envelope !== "object" ||
      !("status" in envelope) ||
      !("headers" in envelope) ||
      !("body" in envelope)
    )
      throw new Error("Invalid relay response");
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
      throw new Error("Invalid relay response");
    const safeHeaders: Record<string, string> = {};
    for (const [key, value] of Object.entries(responseHeaders)) {
      if (
        (key.toLowerCase().startsWith("x-rate-limit") ||
          key.toLowerCase() === "retry-after") &&
        typeof value === "string" &&
        !/[\r\n]/.test(value)
      )
        safeHeaders[key] = value;
    }
    res.writeHead(status, safeHeaders);
    res.end(responseBody);
  } catch {
    if (!res.headersSent) res.writeHead(502, {});
    res.end();
  }
}
