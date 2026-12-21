# Third-party notices

## Kobra X slicer settings

These files are slicer projects saved from Anycubic Slicer Next 2.0.0.3 with its stock Anycubic Kobra X, process and PLA presets:

- `research/colorshift/source-settings/` (4 slots)
- `research/colorshift/source-settings-5slot/` (5 slots)
- `app/src/opticalshift/shell/kobraX5slotProjectSettings.json`, a copy of the 5-slot settings

Every 3MF the tools and the app write, and every archived 3MF in this repository, carries these settings too. They hold the printer's start, end and filament-change G-code and the preset values. The changes made here are the spool colours, the plate's own print settings and the prime tower position.

- **Source:** [Anycubic Slicer Next](https://github.com/ANYCUBIC-3D/AnycubicSlicerNext) by Anycubic, licensed AGPL-3.0. It is based on [OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer), also AGPL-3.0, whose own Kobra X presets (`resources/profiles/Anycubic/`) have the same start and end G-code and mostly the same values.
- **Licence:** they stay under AGPL-3.0 ([LICENSE](LICENSE)). The relicensing rights in [CLA.md](CLA.md) cover contributions, not these files.
