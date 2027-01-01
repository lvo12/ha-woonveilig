<p align="center"><img src="docs/brand/icon.svg" width="96" height="96" alt=""></p>

<h1 align="center">Woonveilig / Egardia for Home Assistant</h1>

<p align="center">Arm, disarm and follow your Woonveilig or Egardia alarm in Home Assistant, locally.</p>

<p align="center">
  <a href="https://github.com/lvo12/ha-woonveilig/releases/latest"><img src="https://img.shields.io/github/v/release/lvo12/ha-woonveilig" alt="Latest release"></a>
  <a href="#installation"><img src="https://img.shields.io/badge/Marketplace-custom%20repository-41BDF5" alt="Home Assistant Marketplace: custom repository"></a>
  <a href="https://github.com/lvo12/ha-woonveilig/actions/workflows/tests.yml"><img src="https://github.com/lvo12/ha-woonveilig/actions/workflows/tests.yml/badge.svg?branch=main" alt="Tests"></a>
  <a href="https://github.com/lvo12/ha-woonveilig/actions/workflows/validate.yml"><img src="https://github.com/lvo12/ha-woonveilig/actions/workflows/validate.yml/badge.svg?branch=main" alt="Validate"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2026.8%2B-18BCF2" alt="Home Assistant 2026.8 or later">
  <a href="LICENSE"><img src="https://img.shields.io/github/license/lvo12/ha-woonveilig" alt="License: MIT"></a>
</p>

<p align="center"><img src="docs/images/dashboard.png" width="860" alt="A Home Assistant dashboard with the Woonveilig alarm panel (disarmed, buttons for arm home and arm away), door, motion, smoke and CO detectors, mains power, the last event, and a smoke detector with a low battery"></p>

The integration talks to the gateway of your alarm system over your own network, the same way
its web interface does. There is no cloud, no account and no extra hardware.

> **Not an official product.** This project is not made, endorsed or supported by Egardia or
> Woonveilig. Their names only describe which systems it works with.

## Features

- **Alarm panel:** disarm, arm home and arm away, and see *Triggered* when the alarm goes off,
  and who armed or disarmed it last. A gateway that uses a second area gets a second panel.
- **Every wireless device** (door contacts, motion, smoke and CO detectors, keypads, remote
  controls) becomes a device in Home Assistant, with its state, battery, connection, tamper switch
  and radio signal strength.
- **The gateway itself:** mains power, its own battery, tamper, radio interference, its own list
  of faults, and the newest entry of its event log, such as who armed the alarm and from which
  keypad.
- Set up from the UI, in English or Dutch. Re-authenticate after a password change, and change the
  address of the gateway without losing anything.
- Tells you when the gateway's local web interface is switched off, at setup and with a repair
  issue, and where to ask for it to be switched on.
- *Download diagnostics* for bug reports, without your password, addresses or device names.
- Devices you add to the gateway show up without a restart.

| The gateway | A door contact | Setup |
|---|---|---|
| <img src="docs/images/gateway-device.png" width="280" alt="The gateway's device page: model HSGW-MAX, firmware, the alarm panel, last event, power, battery, interference and tamper"> | <img src="docs/images/sensor-device.png" width="280" alt="A door contact's device page: open, with battery, connectivity, signal strength 9 and tamper"> | <img src="docs/images/setup.png" width="280" alt="The setup form asking for host, username and password, with help texts"> |

Screenshots use a made-up house.

## Compatibility

Tested with a Woonveilig gateway that reports model **HSGW-MAX** with firmware **0.0.2.19.10**.
Other gateways with the same local web interface, whose welcome page says *SmartHome Gateway*,
will probably work too.

**Arming and disarming** work only on models that were tested on a real alarm: for now the
HSGW-MAX. Gateway types number the alarm modes differently, and a wrong number arms or disarms the
alarm the wrong way; versions before 1.2.1 did exactly that. On another model you still see the
state of the alarm, the sensors and the event log, and a repair issue asks you to report the model.

The integration needs the gateway's local web interface, which Woonveilig has switched off by
default since 2024: read [Local access](#local-access) before you install. Gateways that only offer
Egardia's cloud portal, which is reportedly the case for the GATE-04, are not supported.

Home Assistant also has a built-in [Egardia integration](https://www.home-assistant.io/integrations/egardia/)
for the older GATE-01 to GATE-03. It is set up in YAML, needs the same local access, and shows the
arm state and door contacts. This integration is set up from the UI and adds the other detectors,
the *Triggered* state, the health of every device and the event log.

Does it work with your gateway, or almost? Please [open an issue](https://github.com/lvo12/ha-woonveilig/issues/new/choose)
with its model and firmware, so this list can grow.

You need Home Assistant 2026.8 or later, a gateway with its local web interface switched on, and
the address, user name and password of that web interface. Give the gateway a fixed IP address in
your router.

## Local access

The integration reads the same page you get when you open `http://<gateway address>` in a
browser: the gateway's local web interface. With the firmware update of March 2024, to
0.0.2.19.10, Woonveilig and Egardia switched that interface off, also on gateways that had it
before ([home-assistant/core#112636](https://github.com/home-assistant/core/issues/112636)).

**Check:** open `http://<gateway address>` in a browser on your own network. If the browser asks
for a user name and password, or shows the gateway's welcome page, you're ready. If the page stays
blank, or the browser says the server sent no data, the interface is switched off.

**Ask for it:** email Woonveilig's customer service at
[klantenservice@woonveilig.nl](mailto:klantenservice@woonveilig.nl) (Egardia outside the
Netherlands: the Egardia customer service of your country) and ask them to release the gateway for
local use. They do this on two conditions, which you accept by replying to their email:

1. They can no longer guarantee the security of the system.
2. They can no longer give an operational guarantee or full support.

Users report that the interface was back within an hour to a working day after they replied
([in Dutch](https://github.com/home-assistant/core/issues/112636#issuecomment-2042865770),
[in German](https://github.com/home-assistant/core/issues/112636#issuecomment-2167451331)), and
the gateway this integration was tested with was opened the same way. Not everyone got it that
quickly: in [this forum thread](https://community.home-assistant.io/t/do-not-update-egardia-woonveilig/703731)
one user needed months and, in the end, a factory reset of the gateway.

An email in Dutch can be as short as this:

> **Onderwerp:** Huiscentrale vrijgeven voor lokaal gebruik
>
> Beste klantenservice,
>
> Ik wil mijn WoonVeilig-huiscentrale koppelen aan Home Assistant via de lokale webinterface.
> Willen jullie mijn huiscentrale vrijgeven voor lokaal gebruik? Het e-mailadres van mijn account
> is …
>
> Met vriendelijke groet,

**The integration tells you.** When the gateway refuses the connection or closes it without
answering, setup says that its local web interface is switched off. If that happens while the
integration runs, for three updates in a row, a repair issue appears under *Settings → System →
Repairs*. It goes away by itself once the gateway answers again.

**Firmware updates:** the firmware update button in the Woonveilig app installs new firmware
without asking for confirmation. Whether a later update switches local access off again is not
known; if it does, you get the repair issue above.

<!-- ha-marketplace:exclude-start -->

## Installation

### Marketplace (Home Assistant 2026.11 and later)

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=lvo12&repository=ha-woonveilig&category=integration)

Or by hand:

1. Go to *Settings → Marketplace* and open *Add from link*.
2. Enter `https://github.com/lvo12/ha-woonveilig` as the *GitHub link*, with type *Integration*,
   and select *Add*. If the Marketplace isn't connected to GitHub yet, it asks you to connect it
   first.
3. Open *Woonveilig / Egardia*, select *Install*, and restart Home Assistant.

### HACS (Home Assistant 2026.8 to 2026.10)

1. In HACS, open the ⋮ menu and choose *Custom repositories*.
2. Add `https://github.com/lvo12/ha-woonveilig` with type *Integration*.
3. Search for *Woonveilig / Egardia*, download it, and restart Home Assistant.

### Manually

Copy `custom_components/woonveilig` from the [latest release](https://github.com/lvo12/ha-woonveilig/releases/latest)
(`woonveilig.zip`) into the `custom_components` folder of your Home Assistant configuration, and
restart Home Assistant.

<!-- ha-marketplace:exclude-end -->

## Setup

[![Open your Home Assistant instance and start setting up the integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=woonveilig)

Or go to *Settings → Devices & services → Add integration* and search for *Woonveilig / Egardia*.
Fill in:

- **Host:** the IP address or host name of the gateway, such as `192.168.1.50`, without
  `http://`.
- **Username** and **Password:** the login of the gateway's local web interface, the same one you
  use in the browser.

Home Assistant checks the login before it saves anything.

Afterwards, on the integration's page:

- **Configure** changes how often Home Assistant reads the gateway (default every 60 seconds,
  10 to 3600).
- **Reconfigure** enters a new address for the gateway.
- When the gateway refuses the stored password, Home Assistant asks for a new one.

## Entities

**The gateway** (device *Woonveilig*):

| Entity | Type | What it shows |
|---|---|---|
| Woonveilig | Alarm control panel | Disarmed, armed home, armed away or triggered. *changed_by* says who armed or disarmed last: the panel user, keypad, remote, or *Web*. With two areas: *Area 1* and *Area 2* |
| Power | Binary sensor | On while the gateway has mains power |
| Battery | Binary sensor, diagnostic | On when the gateway's own battery is low |
| Tamper | Binary sensor, diagnostic | On when the gateway's tamper switch is open |
| Interference | Binary sensor, diagnostic | On when the gateway detects radio interference |
| Faults | Binary sensor, diagnostic | On while the gateway's own fault list has entries; the *faults* attribute has them in the gateway's words. Only on gateways that have a fault list |
| Last event | Sensor, timestamp | Time of the newest event log entry; the attributes say what happened, where, and by whom |

**Every wireless device**, named as in the gateway:

| Entity | Type | What it shows |
|---|---|---|
| *(device name)* | Binary sensor | Door open, motion, smoke or CO. Only door contacts and motion, smoke and CO detectors have it |
| Battery | Binary sensor, diagnostic | On when the battery is low |
| Connectivity | Binary sensor, diagnostic | Off when the gateway reports the device as out of order |
| Tamper | Binary sensor, diagnostic | On when the device's cover is open |
| Signal strength | Sensor, diagnostic | Radio signal from 0 to 9, as the gateway reports it |

The gateway's own wording is kept in attributes, such as `condition` ("Out Of Order"),
`battery_status` and `rssi_raw` ("Strong, 9").

## Examples

### Notification when the alarm goes off

[![Open your Home Assistant instance and show the blueprint import dialog with this blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Flvo12%2Fha-woonveilig%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Flvo12%2Fwoonveilig_alarm_notification.yaml)

This [blueprint](blueprints/automation/lvo12/woonveilig_alarm_notification.yaml) sends a
notification to your phone when the alarm goes off. A second line shows the newest entry of the
gateway's event log: the time, what happened, and which detector or keypad. Pick the alarm panel
and the phone with the Home Assistant app.

- By default the notification sounds even when the phone is on silent: a critical alert on
  iPhone, the alarm channel on Android.
- The title and message can be changed, for example into Dutch.
- *More actions* run after the notification, such as turning on all lights.

### Your own automation

The same as a plain automation, to change as you like:

```yaml
alias: Alarm went off
triggers:
  - trigger: state
    entity_id: alarm_control_panel.woonveilig
    to: triggered
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: Alarm!
      message: >-
        The alarm went off. Last event: {{ state_attr('sensor.woonveilig_last_event', 'action') }}
        from {{ state_attr('sensor.woonveilig_last_event', 'source') }}.
      data:
        push:
          interruption-level: critical
```

Warn when a detector's battery runs low:

```yaml
alias: Alarm device battery low
triggers:
  - trigger: state
    entity_id:
      - binary_sensor.smoke_detector_hall_battery
      - binary_sensor.front_door_battery
    to: "on"
actions:
  - action: notify.mobile_app_your_phone
    data:
      message: "{{ trigger.to_state.name }} is low."
```

## Good to know

- **The integration polls.** It reads the gateway every 60 seconds by default. A door that opens
  and closes between two reads can be missed; the gateway's event log, shown in *Last event*,
  still has it. A shorter interval means more requests to the gateway.
- **Arming has no code in Home Assistant.** Anyone who can use the alarm panel entity can arm and
  disarm. Use Home Assistant's users and permissions to limit that.
- **Every command is checked.** If the gateway refuses a command, for example because a door is
  open, you get its own reason. After arming or disarming, the integration reads the mode back:
  if the gateway stays in its mode, you get an error. If it goes to another mode than asked,
  arming and disarming from Home Assistant stay off until you reload the integration, and a repair
  issue tells you to check the alarm.
- **Exit and entry delays** are not shown as *arming* or *pending*. The gateway's timer and
  countdown are available as attributes of the alarm panel.
- **Plain HTTP.** The gateway's web interface has no HTTPS, so keep it on a network you trust,
  such as its own VLAN that only Home Assistant can reach.
- **It's still your alarm system.** Test your automations, and don't rely on Home Assistant as the
  only way to notice an alarm.

## Troubleshooting

- **Cannot connect:** check that you can open `http://<gateway address>` in a browser on the same
  network, and that Home Assistant can reach that address.
- **Local web interface switched off:** the gateway refuses the connection or closes it without
  answering. See [Local access](#local-access).
- **Session expired:** the gateway sometimes refuses the first request after a while with
  *Session expired*. The integration retries once by itself; you only see an error if it keeps
  happening.
- **Debug logging:** on the integration's page, choose *Enable debug logging*, reproduce the
  problem, then disable it again to download the log. Or add this to `configuration.yaml`:

  ```yaml
  logger:
    logs:
      custom_components.woonveilig: debug
  ```

- **Bug reports:** attach the file from *Download diagnostics* on the integration's page.

## How it works

Every update, the integration reads four pages of the gateway's local web interface:
`deviceListGet` (the wireless devices), `panelCondGet` (mode and health), `panelStatusGet` (the
alarm flag) and, every five minutes or when something changes, `logsGet` (the event log) and
`panelFaultGet` (the fault list). At
setup it also reads `welcomeGet` for the model, firmware and MAC address. Arming and disarming use
`panelCondPost`, the same request the gateway's own web page sends. Nothing leaves your network.

## Removal

1. Go to *Settings → Devices & services → Woonveilig / Egardia*, open the ⋮ menu of the gateway
   and choose *Delete*.
2. In *Settings → Marketplace* (or in HACS), open *Woonveilig / Egardia*, uninstall it, and
   restart Home Assistant.

The integration changes nothing on the gateway, so there is nothing to undo there. Local access
stays on until you ask customer service to switch it off.

## Nederlands

Met deze integratie bedien en volg je je Woonveilig- of Egardia-alarm in Home Assistant, lokaal
via je eigen netwerk, zonder cloud of account. Je kunt het alarm in- en uitschakelen (thuis of
volledig), je ziet het als het alarm afgaat, en elke sensor wordt een apparaat met status,
batterij, verbinding, sabotage en signaalsterkte. Van de gateway zelf zie je netstroom, batterij,
storing en de laatste gebeurtenis uit het logboek, bijvoorbeeld wie het alarm met welk bedienpaneel
heeft ingeschakeld.

**Eerst lokale toegang.** De integratie gebruikt de lokale webinterface van de huiscentrale. Sinds
de firmware-update van maart 2024 zet WoonVeilig die uit. Blijft `http://<adres van de huiscentrale>`
in je browser leeg, mail dan [klantenservice@woonveilig.nl](mailto:klantenservice@woonveilig.nl)
met het verzoek je huiscentrale vrij te geven voor lokaal gebruik. Dat doen ze als je akkoord gaat
met twee voorwaarden: ze kunnen de systeemveiligheid niet meer garanderen, en geen werkingsgarantie
en volledige ondersteuning meer geven. Staat de webinterface uit, dan meldt de integratie dat zelf:
bij het instellen, en later met een reparatiemelding. Onder [Local access](#local-access) staan een
voorbeeldmail en links naar ervaringen van anderen.

**Installeren** gaat via de Marketplace (Home Assistant 2026.11 en nieuwer): kies *Instellingen →
Marketplace → Via link toevoegen*, vul `https://github.com/lvo12/ha-woonveilig` in als GitHub-link
met type *Integration*, open daarna *Woonveilig / Egardia*, kies *Installeren* en herstart Home
Assistant. Op 2026.8 tot en met 2026.10 voeg je hem in HACS toe als *custom repository*. Kies daarna
*Instellingen → Apparaten & diensten → Integratie toevoegen* en vul het adres, de gebruikersnaam en
het wachtwoord van de webinterface van je huiscentrale in. De integratie is in het Nederlands en
het Engels; welke taal je ziet, volgt de taal van Home Assistant.

Voor een melding op je telefoon als het alarm afgaat is er een blueprint, zie
[Examples](#examples). De titel en de tekst van de melding kun je in het Nederlands zetten.

Getest met een gateway die zich meldt als HSGW-MAX met firmware 0.0.2.19.10. In- en uitschakelen
vanuit Home Assistant werkt alleen op geteste modellen, omdat gateways de alarmstanden verschillend
nummeren; na elke opdracht leest de integratie de stand terug. Werkt hij met jouw gateway, of bijna? Laat het weten in een [issue](https://github.com/lvo12/ha-woonveilig/issues/new/choose).
Dit is geen officieel product van Egardia of Woonveilig.

## Contributing

Bug reports, reports about other gateway models, translations and pull requests are welcome; see
[CONTRIBUTING.md](CONTRIBUTING.md). Questions go to
[Discussions](https://github.com/lvo12/ha-woonveilig/discussions/categories/q-a). Report security
problems privately, as described in [SECURITY.md](SECURITY.md). Everyone who takes part follows the
[code of conduct](CODE_OF_CONDUCT.md).

## License

[MIT](LICENSE).
