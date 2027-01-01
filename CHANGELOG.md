# Changelog

## v1.4.0 (2027-01-01)

- **The gateway's reason for a refused command.** When the gateway refuses to arm, for example
  because a door is open, the error now shows its own reason instead of a general message.
- **Who armed or disarmed:** the alarm panel's *changed_by* now says who armed or disarmed it
  last, from the gateway's event log: the panel user, the keypad or remote, or *Web*.
- **Faults:** a new diagnostic sensor is on while the gateway's own fault list has entries, with
  the faults in its *faults* attribute. It is read with the event log: every five minutes, and at
  once when the mode, the alarm or the gateway's health changes.
- Diagnostics include the fault list, without the fault texts, as these can name a device.

## v1.3.0 (2027-01-01)

- **Arming and disarming only on tested gateway models.** Gateway types number the alarm modes
  differently, and a wrong number arms or disarms the alarm the wrong way. Home Assistant now arms
  and disarms only gateway models that were tested on a real alarm: for now the HSGW-MAX. Another
  model, or a gateway that doesn't report its model, still shows the state, the sensors and the
  event log; the arm buttons are gone and a repair issue asks to report the model.
- **Every command is checked.** After arming or disarming, the integration reads the mode back
  from the gateway. If the gateway stays in its mode, for example because a door is open, you get
  an error. If it goes to another mode than asked, you get an error and a repair issue, and arming
  and disarming from Home Assistant stay off until the integration is reloaded, so an automation
  can't make it worse.

## v1.2.1 (2027-01-01)

- **Fixed: arm and disarm sent the wrong mode.** *Arm home* armed the alarm fully, *Disarm*
  armed it in home mode and *Arm away* disarmed it. The gateway numbers the modes differently
  from what v1.1.0 and v1.2.0 sent; this showed in the first test on a real gateway. Showing the
  state was not affected. **Update before you arm or disarm from Home Assistant.**

## v1.2.0 (2027-01-01)

- **Local access switched off:** a gateway that refuses the connection, or closes it without
  answering, now gets its own message at setup: its local web interface is switched off, with a
  link to how to get it switched on. While running, Home Assistant shows a repair issue when this
  lasts for three updates in a row, for example after a firmware update, and removes it once the
  gateway answers again.
- **Ready for coming Home Assistant versions:** the wireless devices now name the gateway as their
  hub by its device id, and the gateway's device information is set the current way. Home
  Assistant 2026.8 and later logged warnings about both; the old ways stop working in 2027.8 and
  2027.12.
- **Needs Home Assistant 2026.8 or later**, up from 2026.3. Older versions keep v1.1.0.
- A connection that the gateway closed without answering is retried once, like an expired session.

## v1.1.0 (2026-12-31)

First public release. Version 1.0 ran privately; an installation of it upgrades in place and keeps
its entity IDs.

- **Alarm triggered:** the alarm panel now shows *Triggered* when the alarm goes off, read from the
  gateway's alarm flag. Before, it only knew disarmed, armed home and armed away.
- **An unknown mode is shown as unknown**, never as disarmed.
- **Second area:** a gateway with devices in area 2 gets a second alarm panel.
- **Gateway health:** new entities for mains power, the gateway battery, tamper and radio
  interference, and a *Last event* sensor with the newest entry of the gateway's event log.
- **Expired sessions:** the gateway sometimes refuses the first request of a new session with
  *Session expired*. The integration now retries once instead of failing, and setup no longer
  reports such a refusal as a wrong password.
- **Errors are reported:** a failed arm or disarm command now shows an error instead of only
  logging it, and a gateway that stops answering makes its entities unavailable.
- **Setup:** the gateway is identified by its MAC address instead of its IP address, so a new
  address can be entered with *Reconfigure*. A changed password asks for a new login. The update
  interval moved to the integration's options.
- **New devices** added to the gateway appear without a restart; devices it no longer lists can be
  deleted.
- **Diagnostics:** *Download diagnostics* gives the gateway's answers without the password,
  addresses, or the names of devices and users.
- **Translations:** English and Dutch. Entity names follow Home Assistant's language; the old
  fixed Dutch names are gone, but existing entity IDs stay the same.
- Own icon, shown in Home Assistant 2026.3 and later.
- Tests against a simulated gateway, and CI with ruff, pytest, hassfest and the HACS validation.
