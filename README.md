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
- An optional gate/door-unlock button is available (see
  [Setup](#optional-gate-door-unlock-button)), **off by default**. It is
  confirmed physically working only on one VIDOS M11W-X (channel 1, lock
  1); other channels, locks or Qualvision-OEM devices are unconfirmed and
  it may do nothing, or something unexpected. It deliberately does **not**
  cover a driveway/garage gate — only a door/pedestrian-gate lock wired
  directly to the panel.
- Doorbell/call event notifications are **not implemented yet** — see
  [Roadmap](#roadmap).

If any of this is a problem for your use case, do not install it.

## What it does

- Adds a camera entity to Home Assistant showing the live LAN video feed.
- Runs the connection to your device as a small background bridge, using
  the [`quii-helper`](https://github.com/xaer981/quii-helper) Python
  library, and republishes it as a local RTSP stream that Home Assistant's
  built-in `camera`/`stream` support consumes directly.
- The monitor is contacted only while someone is watching: the LAN video
  session opens when a viewer (dashboard, thumbnail, go2rtc) connects and
  closes after about a minute without viewers, so the VIDOS X app or another
  client can use the monitor in between. The first view therefore takes a
  couple of seconds longer to start.
- Video stays on the LAN. The vendor cloud is contacted again only to recover a stream key after the monitor rotates it (see [Rotated stream key](#rotated-stream-key)).

## What it does not do

- No driveway or garage gate control — only an optional door/pedestrian-gate
  lock button, off by default (see
  [Setup](#optional-gate-door-unlock-button)).
- Audio is on by default and can be turned off (see [Audio](#audio)) —
  confirmed working on one VIDOS M11W-X; the underlying library still
  documents its G.711 support as experimental.
- No doorbell/call-event sensor yet, and likely none that's a real push
  notification — see [Roadmap](#roadmap) for why.
- No two-way talk yet.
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
kind of credentials as path A. Later cloud lookups happen only for stream-key recovery. It does not retry
automatically on failure, since retrying after an ambiguous result could
register an unwanted extra account on the device.

Monitors found on your network (port 34567 open) are suggested as the
address in the setup form; you can still type one. Port, channel, stream
quality and the OEM/app values are prefilled under **Advanced settings**.

Either way, the integration opens a brief LAN connection before saving the
device, so a wrong IP, port or credential fails clearly at setup time
instead of leaving a broken camera entity behind.

### Rotated stream key

The monitor can change (rotate) its stream key; the old key then still logs
in on the LAN but yields no decodable video. Stream-key recovery is always
on: after a rejected LAN session or a connection that produces no video for
45 seconds, HA logs in to the vendor service with the entry's existing
technical account and fetches the current key.

A registration made in HA saves its technical account automatically (in
the entry's options). Entries created with manually entered credentials, or
by earlier versions, have no account yet: the next time you open
**Configure**, HA asks for `account`, `password` and `client_uuid` from the
private registration record (leave the account empty to skip). If you only
have a current stream key, choose **Reconfigure** in the entry menu to
replace the key locally. Keep the private registration record and backups
private.

If the monitor keeps rejecting the session or sending no video and no
newer key is available, Home Assistant shows a repair notice with the
monitor's address; it disappears by itself once video works again.

A failed lookup leaves the saved key in use. A different key is tried in RAM
and saved only after a playable LAN stream appears. Lookups are limited to one
per 15 minutes per running entry. A working stream uses no cloud requests,
and normal network connection failures retry locally. Key recovery never
registers another account or sends door commands.

### Optional gate/door-unlock button

After setup, open the integration's entry and click **Configure** to reach
its options. There you can turn on **"Enable the gate/door-unlock
button"**, which adds a button entity that sends one local
`set.device.opendoor` command — the same command the vendor app sends when
you tap its key icon.

This is **off by default** and confirmed physically working only on one
VIDOS M11W-X monitor, on channel 1 / lock 1 (its pedestrian-gate door
lock). It is **not** for a driveway or garage gate. Other channels, locks,
or Qualvision-OEM devices are unconfirmed — enabling it there may do
nothing, or something unexpected. See
[docs/vidos_protokol.md §7.1](https://github.com/bartekc7/dom-smart-home/blob/main/docs/vidos_protokol.md#71-otwieranie-furtki--potwierdzone-fizycznie)
for how this was reverse-engineered and confirmed.

It can also be enabled right when registering a device, with the PIN you
already entered there (a checkbox on the registration step).

Turning it on requires entering the device's admin PIN, which Home
Assistant then stores (in the config entry's options) because the command
needs it on every call. The button never retries automatically: the
device accepting the command does not confirm the lock actually moved,
and blindly repeating an unconfirmed command could have unexpected
effects on the gate.

## Audio

Options → **"Include audio in the stream"**, on by default. This turns on
the underlying library's G.711 audio support in the same RTSP stream.
Confirmed working on one VIDOS M11W-X (2026-11-28); the library itself
still documents this support as experimental, so other Qualvision-OEM
devices are not guaranteed to behave the same way.

## Roadmap

- [ ] Doorbell/call event sensor — genuinely unresolved, not just
      unimplemented. The library has no real push notification for an
      incoming call. The two paths it does offer are a cloud call-history
      poll (`get_call_events()`), which would reintroduce the cloud
      dependency this integration otherwise avoids after setup, or a
      local archive-polling watcher (`watch_archive_events()`) that the
      library itself documents as "not confirmed doorbell calls" and that
      depends on the device having automatic picture/video saving turned
      on. Neither has been validated against a real ring on this
      hardware. An issue with a confirmed test is welcome before either
      is wired in.
- [ ] Two-way talk — the library supports it (computer microphone to the
      device), but Home Assistant has no built-in push-to-talk UI for a
      camera entity, so this would need its own interface design, not
      just wiring an existing call.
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
