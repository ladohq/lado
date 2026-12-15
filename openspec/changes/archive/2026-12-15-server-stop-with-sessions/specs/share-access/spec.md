## MODIFIED Requirements

### Requirement: The dialog says how to publish LADO on loopback

The dialog "Open LADO on another device" SHALL show:
- `loopback` outside a container: that other devices cannot reach this server, and the
  command `lado ui --host 0.0.0.0` with a copy button;
- `loopback` in a container: that LADO is published for this computer only, and the
  `.env` lines `LADO_LISTEN=0.0.0.0` and `LADO_PUBLIC_HOST=<this computer's name>` with
  `docker compose up -d`.

#### Scenario: A server on loopback
- **WHEN** the human opens the dialog on a server on 127.0.0.1 outside a container
- **THEN** it shows no QR code and no link, and the command `lado ui --host
  0.0.0.0` with a copy button
