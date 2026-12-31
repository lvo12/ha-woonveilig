# Security

## Reporting a problem

Report security problems privately through GitHub's
[private report form](https://github.com/lvo12/ha-woonveilig/security/advisories/new), not in a
public issue. You'll get an answer within a week.

Examples of what to report: the integration exposing the gateway password, diagnostics that leak
private data, or a way to arm or disarm the alarm without permission in Home Assistant.

## Supported versions

Only the latest release gets fixes.

## Things to know

- The gateway's local web interface only speaks plain HTTP with basic authentication; it has no
  HTTPS. Anyone who can watch the traffic between Home Assistant and the gateway can read the
  password. Keep the gateway on a trusted network, or on its own VLAN that only Home Assistant
  can reach.
- Home Assistant stores the password in its configuration, like other integrations do.
- Anyone who can use the alarm panel entity in Home Assistant can arm and disarm the alarm. Use
  Home Assistant's users and permissions to limit that.
- *Download diagnostics* leaves out the password, the user name, addresses, and the names of your
  devices and panel users.
