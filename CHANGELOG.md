# Changelog

All notable changes to ModLab are listed here. Versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.1.0] - 2026-12-17

### Fixed
- English interface, everywhere: text from the server (errors, status lines, explanations and advice from all
  plugins and the fh6synth audio builder) and text that pages build themselves was often still Dutch. About 1,600
  sentences were added to `ui/i18n-en.js` (e.g. the tuning sheet, handling advice, surface parameters, audio build
  warnings and the RPM analysis). Pages with their own word lists also translate server text that looks Dutch,
  including short labels such as *Banden*, without touching text that is already English.
- Job logs and other server logs (start page, audio build, Automatic audio mod, HUD, crash log, logos & loading
  screens, handling) are now translated too; timestamps and `[part]` prefixes stay as they are.
- Text with several lines (e.g. the build summary on the engine workbench) keeps its line breaks in English.
- Files the server makes follow the chosen language: the printable tuning sheet and its CSV, the readme in the
  handling zip (`README.txt` / `LEESMIJ.txt`), the source list in the mediapc zip and the diff headers in the handling
  preview.
- FH6 Map: the in-game map stayed black, even after switching back to *Original*. *Original* only removed what ModLab
  had recorded itself, so loose tiles from earlier attempts (or an empty `Map_Brio_<season>` folder), a map zip set
  from the Textures page and `zipmanifest.user.xml` lines pointing to a missing zip stayed behind, and the game kept
  loading them. *Original* now cleans up every map file in `mediapc` (with a backup on the game PC), and installing
  the map as a zip removes stray loose tiles first. The page warns when such leftovers are found.

### Added
- Sentence templates in the translation dictionary: a key with `{}` stands for any text (a name, path or another
  message), e.g. `"{} niet gevonden": "{} not found"`; long messages are also translated part by part.
- `plugins/i18n_server.py`: the same translation on the server side, for files the server makes. The language comes
  from `?lang=` or the `modlab-lang` cookie that the pages now set.
- `tests/test_i18n.py`: checks that every Dutch text in the server code has an English translation and that the
  server and the browser translate exactly the same way.
- FH6 Map: *Map black in the game? Find the problem*, with two tests that each need one game start: the original tiles
  byte for byte (tests the zip, the manifest and the loader) and the original tiles re-encoded without a style (tests
  the texture encoder).

## [1.0.0] - 2026-12-14

First public release.

### Added
- One-line installers: `install.sh` for Linux (amd64/arm64) and `install.ps1` for Windows (Docker Desktop with WSL 2).
  Running the same command again updates ModLab; your `.env` and `data` folder are never overwritten.
- Prebuilt image `ghcr.io/jbogaert-labs/modlab` for amd64 and arm64.
- Forza Horizon 6 tools: engine audio (recording search, analysis, building, automatic audio mod, simulator), sound per
  car, handling and telemetry, game settings, weather, sky & time, lights, tyre smoke, HUD, quick start, map,
  liveries, textures, logos & loading screens, parts, pause-menu addon, radio, mod manager with health check, backup
  and crash log. Every tool makes a backup on the game PC before it writes anything.
- ReShade: preset builder, INI editor, live preview and in-game testing.
- AI assistant: local Ollama or a cloud API, with a queue, a GPU window and a pause button for gaming.
- Dutch and English user interface.
- Requirements based on measurements (about 170 MB RAM and 1.8 GB disk at rest).
- *Admin → About & updates* on the start page, with links to sponsor the project.
- *Experimental* label on plugins that are not stable yet.
- Licensed under the GNU AGPL-3.0.
