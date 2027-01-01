This local integration uses text source code from:

- twinleafgg/twinleafgg, commit `4b36f32f56db149dd847e57ff75878731012f83d`.
  Repository: https://github.com/twinleafgg/twinleafgg
  Upstream README and package metadata declare MIT. The upstream README credits
  Keeshii + TheEPSD and https://github.com/keeshii/ryuu-play as its foundation.
  The unmodified upstream README is retained in `vendor/twinleaf/UPSTREAM-README.md`.
  The foundation's copyright and MIT terms are retained in `licenses/ryuu-play-MIT.txt`.
- type-null/PTCG-database, commit `18e0de2feb7a35ebe4296ede0ba6cc768961489b`.
  Repository: https://github.com/type-null/PTCG-database
  Card metadata is a community snapshot; it is not a certification of complete
  official coverage. Copyright and terms: `licenses/PTCG-database-MIT.txt`.
- @progress/pako-esm 1.0.1. Terms: `licenses/pako-esm-LICENSE.md`.
- esbuild 0.28.2, a build-time dependency. Terms: `licenses/esbuild-LICENSE.md`.
- Node.js runtime, if included in a build: its own bundled license and dependency
  notices must be included as `licenses/Node-LICENSE.txt`.

No client media, audio, account database, authentication server, or original
network server is required or started by this integration. Pokémon card names,
characters, rules and artwork belong to their respective rightsholders. No
artwork files are included by this module.

Local changes to upstream source:

The complete local change summary is retained in `LOCAL_PATCHES.md`.

- Numeric sort for permutation validation in ShuffleDeckPrompt,
  ShuffleHandPrompt, ShufflePrizesPrompt and OrderCardsPrompt. Default JavaScript
  string ordering rejected legal permutations containing indexes >= 10.

Additional adapters and effect overlays live outside the upstream directory.
The Arven's Skwovet missing attack effect is bound by exact original text to a
closed template in `config/native_effect_templates.json`, with attack-effect
prevention applied by the shared rules engine.

This integration has not been submitted upstream.
