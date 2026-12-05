# EnvAtlas configuration audit

Example: ".env.example"

## Missing from example

- PUBLIC_API_ENDPOINT: "client.ts":1
- SERVICE_REGION: "server.py":4

## Documented and detected

- APP_PORT: "server.py":3

## Example only (not necessarily unused)

- LEGACY_MODE

Dynamic or unsupported locations: 1.
Skipped files: 0.
Source limit reached: no.

Static names only. Presence does not prove a variable is required.
