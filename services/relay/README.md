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
  the limits.
- It answers `GET /health` with `{"ok": true}`.

## Running it

The service needs Python 3.12 and no other package.

```bash
RELAY_TOKEN=$(openssl rand -hex 24) RELAY_PORT=8788 python3 -m relay_service
```

The token must be the same in the app and in the service. The app takes it from
the path of the address, so the address of a relay with a token looks like
`http://192.168.111.24:8788/relay/<token>`. A relay in a private network may
use `http`, every other relay needs `https`.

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

The tests never call the trade site. A fake answers every request.

```bash
python3 -m unittest discover -s tests
```
