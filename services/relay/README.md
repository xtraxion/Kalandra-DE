# The relay service of Kalandra

The relay stands between the app and the trade site. The app sends its trade
requests to the relay, and the relay sends them on without the session of the
user. The trade site then sees the address of the relay and not the address of
the user.

## What the relay does

- It takes a request at `POST /relay` and passes it on to the trade site.
- It passes on the headers `accept` and `content-type`, and nothing else. A
  cookie or a token of the user never reaches the trade site.
- It only answers for the hosts of the trade site and for the paths below
  `/api/trade2/`.
- It gives back the rate limit headers of the trade site, so the app can read
  the limits. A `429` of the trade site keeps its status and its headers.
- It answers `GET /health` with `{"ok": true}`.
- It follows no redirect of the trade site, so the trade site cannot send the
  relay to another address.
- It reads one `Content-Length`, refuses a request with a `Transfer-Encoding`,
  and closes the connection when the length is missing, malformed or too large.
- It waits at most 15 seconds for a client, and reads at most 8 MB from the
  trade site.

## Running it

The service needs Python 3.12 and no other package. It has no `pyproject.toml`
and needs none: run it from the folder of the service.

```bash
cd services/relay
RELAY_TOKEN=$(openssl rand -hex 24) RELAY_PORT=8788 python3 -m relay_service
```

The token must be the same in the app and in the service. It is required, so
the relay stops when no token is set. The app takes the token from the path of
the address, so the address of a relay with a token looks like
`http://192.168.111.24:8788/relay/<token>`. A relay in a private network may
use `http`, every other relay needs `https`.

The relay listens on `127.0.0.1` by default. A relay that other machines in the
network use needs the address of the machine, which the setting `RELAY_HOST`
gives:

```bash
RELAY_TOKEN=<the token> RELAY_HOST=192.168.111.24 python3 -m relay_service
```

## As a systemd service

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

The file `relay.env` holds the token and the port:

```bash
RELAY_TOKEN=<the token>
RELAY_PORT=8788
```

The file needs the rights of the root user only:

```bash
chmod 600 /opt/kalandra-relay/relay.env
```

## The tests

The tests never call the trade site. A fake answers every request, and a guard
refuses every name and address that leaves the machine.

```bash
cd services/relay
python3 -m unittest discover -s tests
```
