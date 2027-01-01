# Local rules integration changes

The pinned source is `twinleafgg/twinleafgg` commit
`4b36f32f56db149dd847e57ff75878731012f83d`. Source is retained under `vendor/twinleaf`.

| Component | Local change |
| --- | --- |
| Shuffle/order prompts | Numeric permutation validation for indexes >= 10. |
| Modern Rare Candy | Modern implementation for Mega Evolution printings, including alternate art; reject either player's first turn. |
| Energy Retrieval | Correct up-to-two wording; remove duplicate move dispatch. |
| Arven's Skwovet | Exact-text template discards opposing Active tools before damage, through attack-effect prevention. |
| Paldean Tauros | Count injured Tauros Pokémon, rather than damage HP or counters. |
| Wigglytuff | Count Benched Round users; preserve the printed multiplier. |
| Toxtricity | Dark Benched targets only; correct HP; place two counters after attachment. |
| Watchog | Remove nonexistent extra attack damage from text; correct Low Kick cost; choose one card per heads. |
| Pikachu 30C 24/25 | Correct attack list, recoil attack index and base damage. |
| Eelektrik ASC | Explicit modern mark and wording; inherited effect already restricts Basic Lightning Energy and Bench. |
| Bronzong / Jigglypuff / Doublade | Correct printed multiplier; preserve explicit effect result, including zero. |
| Naclstack / Dartrix / Mow Rotom | Correct printed base damage. |
| Steven's Skarmory | Avoid extra base damage on Active; require two distinct targets when available. |
| Walking Wake | Printed multiplier; explicitly zero damage before optional counter placement and sum actual counters. |
| Whimsicott ex | Resume the attack once after all attachments, then shuffle; explicit Trainer-count damage. |
| Galvantula | Printed multiplier; discard physical Lightning-providing cards once, including wildcard providers. |
| Espeon ex / Jellicent ex | Correct printed resistance. |

Data-driven metadata corrections are separately recorded in
`data/metadata_overrides.json`, with expected original values and bilingual source
evidence. The upstream weakness encoding uses an omitted value for x2; explicit
numeric values represent additive older-format weakness. The adapter preserves
that distinction.

Own adapters, registry generation, opaque views, replay fingerprinting, local IPC,
and UI live outside the vendor directory. No changes have been submitted upstream.

`shared_effects.ts` and `src/shared_effects.py` interpret the same closed,
parameterized families in `config/effect_template_families.json`. Card-specific
values and usage restrictions are stored separately in `shared_card_effects.json`;
legacy zone/attachment and native tool bindings reference the same library.
Both `effect_templates.ts` and `src/effect_templates.py` validate parameter types
and substitute data references without evaluating code. The generator requires whole text
for Trainer clauses and previously validated bilingual printing bindings for
Pokemon abilities. Draws, discard costs, first-turn exceptions, conditional Prize
counts, per-copy limits, and global ability limits are independently regression
tested in both engines. The original probability executor keeps physical token
tracking and its staged random observations; it never peeks at a native hidden
deck to choose a strategy. These bindings do not imply full duel probability
integration or support for every attack/effect in the loaded catalog.

These fixes and representative regression tests do not certify every upstream
card or all combinations of effects. Coverage remains explicitly incomplete.
