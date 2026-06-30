# WG-UI

A web panel for running a WireGuard VPN server. It wraps the official
[`linuxserver/wireguard`](https://docs.linuxserver.io/images/docker-wireguard/)
container and gives you somewhere to add clients, hand out their configs, and
see who's connected — instead of editing `wg0.conf` by hand and shelling into
the box every time.

It's a Python app (FastAPI). It runs on the host, installs Docker if the machine
doesn't have it, and manages the WireGuard container for you.

![WG-UI dashboard](docs/dashboard.png)

## What it does

- Add and remove clients. Each one gets a QR code and a downloadable `.conf`.
- Show every peer's state at a glance: online or not, last handshake, data in/out.
- Turn a peer off without deleting it.
- Edit the server side: public endpoint, listen port, address range, DNS, MTU, NAT.
- Install Docker on first run across the usual distros (apt, dnf, yum, pacman,
  zypper, apk), pull the image and start the container — output streamed to the page.
- Light and dark themes.

Client changes go in with `wg syncconf`, so adding or removing someone doesn't
drop the tunnels that are already connected.

## Requirements

- A Linux host with the WireGuard kernel module. Anything on kernel 5.6+ has it.
- Python 3.11 or newer.
- Root. The panel installs Docker and runs a container, and that container owns
  its config files as root.

## Deploy

Clone the repo and run the installer. With root it creates a virtualenv,
installs the pinned dependencies, and adds a systemd service so the panel comes
back after a reboot.

```bash
git clone https://github.com/Sir-MmD/wg-ui.git
cd wg-ui
sudo ./install.sh
```

Open `http://<server-ip>:2055` and sign in with `admin` / `admin`. Change that
password under **Settings** before the panel is reachable from anywhere.

The rest happens in the UI:

1. **System** — install Docker (skipped if it's already running), then deploy the
   WireGuard container.
2. **Server** — confirm your public endpoint. It's detected on first run via
   Cloudflare; the *Detect* button refreshes it.
3. **Peers** — add a client, scan the QR or download the config, done.

### Without systemd

```bash
./install.sh --no-service     # venv + dependencies only
sudo python3 run.py           # serves on :2055
```

`run.py` re-execs itself inside the project virtualenv, so `python3 run.py` and
`./.venv/bin/python run.py` both work.

### Why it isn't a compose file

The panel runs on the host on purpose — it installs Docker and drives the daemon,
which a container can't do for itself. The WireGuard *server* is the container;
the panel that manages it is not.

## Configuration

Read from `WGUI_`-prefixed environment variables, or a `.env` file in the project
root. All optional.

| Variable | Default | |
|---|---|---|
| `WGUI_PORT` | `2055` | Panel port |
| `WGUI_HOST` | `0.0.0.0` | Bind address |
| `WGUI_DB_PATH` | `./wg-ui.db` | SQLite database (next to the code) |
| `WGUI_DATA_DIR` | `./data` | Secret key + the WireGuard config volume |
| `WGUI_DOCKER_IMAGE` | `lscr.io/linuxserver/wireguard:latest` | Backend image |
| `WGUI_CONTAINER_NAME` | `wg-ui-wireguard` | Container name |
| `WGUI_EGRESS_INTERFACE` | `eth0` | Interface used for NAT inside the container |

## Screenshots

| Peers | Client config |
|---|---|
| ![Peers](docs/peers.png) | ![Peer detail](docs/peer-detail.png) |
| **System / install** | **Dark mode** |
| ![System](docs/system.png) | ![Dark mode](docs/dashboard-dark.png) |

## How it works

The server interface is rendered to `data/wireguard/wg_confs/wg0.conf` and the
container brings it up. A second, stripped copy holding only the peers is what
`wg syncconf` reads when something changes at runtime.

Keys are Curve25519, generated in Python with `cryptography`; every peer also
gets a preshared key, so the `wg` binary isn't needed on the host. Passwords are
hashed with PBKDF2 from the standard library (no native build step), and the
session cookie is signed with a key kept at `data/secret.key` (`0600`). Live
stats are parsed from `wg show wg0 dump` inside the container.

Dependencies are pinned — `requirements.txt` for the direct ones,
`requirements.lock` for the full set, verified on CPython 3.14.

## Notes

The panel speaks plain HTTP. If it's exposed beyond a trusted network, put it
behind a reverse proxy that terminates TLS. The default `admin/admin` login
warns you until it's changed.

## License

MIT
