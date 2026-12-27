# Runbook: running a relay server

How to run `services/relay/` on a machine, how to check it, and how to point the app at it. What the service does:
[services/relay/README.md](../../../services/relay/README.md).

The relay stands between the app and the trade site. The app sends its trade requests to the relay, and the relay
sends them on without the session of the user. The trade site then sees the address of the relay and not the address
of the user.

A relay is a change to the outside: the trade site counts the requests of the relay against the limits of its
address. Ask the maintainer before a deploy ([AGENTS.md](../../../AGENTS.md), Safety).

## What the relay answers

| Request | Answer |
| --- | --- |
| `POST /relay` with the envelope of the app | the answer of the trade site, as the envelope `{"status": ..., "headers": ..., "body": ...}` |
| `POST /relay` without the token of the relay | `403` |
| `POST /relay` for a host that is not a host of the trade site | `403` |
| `POST /relay` for a path outside `/api/trade2/` | `403` |
| `POST /relay` with a body that is not base64 | `400` |
| `POST /relay` without a `Content-Length`, with a `Transfer-Encoding` or with a length that is too large | `411`, `400` or `413` |
| `GET /health` | `{"ok": true}` |

The service passes on the headers `accept` and `content-type` and nothing else, so a cookie or a token of the user
never reaches the trade site. It gives back the rate limit headers of the trade site, so the app can read the limits
and the user sees the same limits as without a relay. It follows no redirect of the trade site, and it closes every
connection it answers, so a request that it refuses cannot change the next request on the same connection.

## Setup, once

The service needs Python 3.12 and no other package.

1. Copy `services/relay/` to the machine, for example to `/opt/kalandra-relay/`.
2. Make a token and put it in `/opt/kalandra-relay/relay.env`, readable by its owner only:

   ```bash
   cd /opt/kalandra-relay
   printf 'RELAY_TOKEN=%s\nRELAY_PORT=8788\nRELAY_HOST=192.168.111.24\n' "$(openssl rand -hex 24)" > relay.env
   chmod 600 relay.env
   ```

   `RELAY_HOST` is the address of the machine. Without it the service listens on `127.0.0.1`, so no other machine
   reaches it.

3. Put the systemd unit in `/etc/systemd/system/kalandra-relay.service`:

   ```ini
   [Unit]
   Description=Kalandra relay
   After=network.target

   [Service]
   Type=simple
   EnvironmentFile=/opt/kalandra-relay/relay.env
   WorkingDirectory=/opt/kalandra-relay
   ExecStart=/usr/bin/python3 -m relay_service
   Restart=on-failure

   [Install]
   WantedBy=multi-user.target
   ```

4. Start the service:

   ```bash
   systemctl daemon-reload
   systemctl enable --now kalandra-relay.service
   ```

The service listens on `127.0.0.1` unless `RELAY_HOST` names another address of the machine. A relay in a private
network needs the address of the machine, so that the other machines of the network reach it. A relay outside the
private network needs a reverse proxy that ends TLS, because the app accepts `http` only for a host in a private
network. The service needs the token of `relay.env` on every request and stops without it, so it never runs as an
open forwarder.

## Point the app at the relay

The app reads the setting "Relay server" under Settings, Price overlay. It holds one address per line:

```text
http://192.168.111.24:8788/relay/<the token>
```

The token of the service stands in the path of the address, and the app sends it in the header `x-relay-token`. A
relay in a private network may use `http`, every other relay needs `https`.

With more than one address in the setting, the app uses the first relay that answers. It goes on to the next relay
when one gives no answer at all, for example when the machine is off. The app does not distribute requests across
relays: another relay is used only when an earlier one does not answer. The rate limits of the trade site depend on the
rules in its response. A relay does not guarantee anonymity and does not change the rules of the trade site.

## Check it

1. `systemctl is-active kalandra-relay.service` prints `active`.
2. `curl -s http://127.0.0.1:8788/health` prints `{"ok": true}`.
3. `curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8788/relay` prints `403`. The service rejects
   the request because it has no token.
4. `journalctl -u kalandra-relay.service -n 20` shows one line per request, with the method, the path and the status
   of the trade site. It shows no token and no cookie.
5. With the app: set the address in the setting and start a price check. The app sends its requests to the relay, and
   the line of the relay shows the request and the status.

## When it fails

- `systemctl is-active` prints `failed`: read `journalctl -u kalandra-relay.service -n 50`. A traceback at the start
  means the service could not read its settings; check that `/opt/kalandra-relay/relay.env` exists and that the
  `WorkingDirectory` holds the `relay_service` folder.
- The app shows no prices and the log of the relay shows no request: the app did not reach the relay. Check the
  address in the setting. A host outside a private network with `http` is refused by the app, and the app shows the
  address as unusable below the field.
- The app shows no prices and the log of the relay shows `rejected a request without a valid token`: the token of the
  setting and the token of the service differ.
- The log of the relay shows `rejected a request for <host><path>`: the app asked for a host or a path that the
  service does not forward.
- The service answers `502` and the log shows `error forwarding`: the machine did not reach the trade site. Check the
  connection of the machine.
- The app shows the limits of the trade site but no result: the trade site answered with a status above 400, and the
  service passes it on as it is.

## Stop it

```bash
systemctl disable --now kalandra-relay.service
```

The app then gives the answer `502` for every request of the trade site, as long as the setting holds the address of
the stopped relay.
