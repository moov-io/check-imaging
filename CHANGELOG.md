# Changelog

## v0.2.1 (Released 2026-12-29)

- Install `zstd` in the Docker image so that the Ollama install script can extract its archive and the image builds.
- Add a CI job that builds the Docker image. The job does not push the image.
- Test Python 3.12, 3.13 and 3.14 in CI, and list these versions in the README. The Docker image uses Python 3.14.
- Document how to install ImageMagick and MagickWand on a host, and add an example for the X9 TIFF helper.
- Mark the example `image_url` values as placeholders.
- Document that the deposit ticket functions need a MICR font and that the HTTP API does not call them. `create_deposit_ticket_front` now raises `RuntimeError` and names the `MICR` font when ImageMagick does not list a font named `MICR` or raises an error that it cannot read that font, as ImageMagick 6 does.
- Ignore `openapi.json` and add a `.dockerignore` file.
- Document the Docker image size and that the container runs as root.
