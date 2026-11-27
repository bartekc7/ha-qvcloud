# QVCloud Camera for Home Assistant

A Home Assistant integration that shows the local (LAN) video feed of a
**Qualvision-OEM video intercom / camera monitor** — such as a **VIDOS
M11W-X** — without needing the vendor's mobile app running, and without the
video ever leaving your LAN during normal operation.

## ⚠️ Disclaimer

This is an **unofficial, independently reverse-engineered client**. It is
**not affiliated with, endorsed by, or supported by Vidos, Qualvision, or
any OEM reseller of their hardware.** It was built by inspecting the public
VIDOS X mobile app and a monitor the author owns.

- Use it entirely at your own risk.
- It may stop working after a firmware update on your device, or a change
  on the vendor's cloud side — there is no guarantee of long-term
  compatibility.
- It has been tested against **one specific device** (VIDOS M11W-X). Other
  Qualvision-OEM devices/apps may use different protocol constants; the
  "cloud bootstrap" step in the config flow lets you override them, but
  success is not guaranteed.
- This integration deliberately does **not** expose door/gate control, even
  though the underlying library can do it on some devices. Scope here is
  video only.
- Doorbell/call event notifications are **not implemented yet** — see
  [Roadmap](#roadmap).

If any of this is a problem for your use case, do not install it.

## What it does

- Adds a camera entity to Home Assistant showing the live LAN video feed.
- Runs the connection to your device as a small background bridge, using
  the [`quii-helper`](https://github.com/xaer981/quii-helper) Python
  library, and republishes it as a local RTSP stream that Home Assistant's
  built-in `camera`/`stream` support consumes directly.
- After the one-time setup, it never talks to the vendor cloud again.

## What it does not do

- No door, gate or lock control.
- No audio yet (the underlying library supports it; not wired up here
  yet).
- No doorbell/call-event sensor yet.
- No recording/storage management — pair this with Home Assistant's own
  recording features (or your NVR) if you need that.

## Installation (HACS)

1. In Home Assistant, open **HACS → ⋮ → Custom repositories**.
2. Add this repository's URL (`https://github.com/bartekc7/ha-qvcloud`),
   category **Integration**.
3. Install **QVCloud Camera**, then restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration → QVCloud
   Camera**.

## Setup

The config flow offers two paths:

### A. I already have credentials

If you already obtained a `device_id` / `stream_key` / `auth_code` pair
yourself (for example with `quii-helper bootstrap` on a computer, following
[quii-helper's own instructions](https://github.com/xaer981/quii-helper#3-first-run-cloud-setup-and-key-save)),
choose **"I already have a device id / stream key / auth code"** and enter
them along with your device's LAN IP address and port (`34567` by
default).

### B. Register this device from Home Assistant

Choose **"Register this device (I only have its admin PIN)"**. This path
does **not** need a vendor-app account login — only two things you already
have on the device itself:

- the **device/user ID** (shown on the device, e.g. in its Wi-Fi QR-code
  settings screen), and
- the device's **admin PIN**.

This performs the same "no-login" registration the vendor app itself does
the first time it sees a device without a configured account: it registers
a new, separate technical account on the vendor's server and gets back a
device id / stream key / auth code for LAN-only use afterwards. The
OEM/app-identification fields are pre-filled with the values found on a
VIDOS M11W-X; if your device uses a different Qualvision-OEM app, you may
need to find its own values (see
[docs/vidos_protokol.md](https://github.com/bartekc7/dom-smart-home/blob/main/docs/vidos_protokol.md)
for how this was reverse-engineered, and `quii-helper`'s
[setup docs](https://github.com/xaer981/quii-helper/blob/main/docs/setup.md)).

This step contacts the vendor's cloud **exactly once**, to obtain the same
kind of credentials as path A. After that, the integration behaves exactly
like path A and does not depend on the cloud again. It does not retry
automatically on failure, since retrying after an ambiguous result could
register an unwanted extra account on the device.

Either way, the integration opens a brief LAN connection before saving the
device, so a wrong IP, port or credential fails clearly at setup time
instead of leaving a broken camera entity behind.

## Roadmap

- [ ] Audio.
- [ ] Doorbell/call event sensor.
- [ ] Snapshot support (`camera.snapshot()`) as a fallback when live
      streaming isn't wanted.

Contributions welcome — please open an issue first to discuss scope,
especially anything cloud- or door-control-related, given the disclaimer
above.

## Credits

Built on top of [`quii-helper`](https://github.com/xaer981/quii-helper) by
[xaer981](https://github.com/xaer981), which does the actual protocol work.
Please consider [supporting that project](https://boosty.to/xaer981) if
this is useful to you.

## License

MIT — see [LICENSE](LICENSE).
