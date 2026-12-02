# eFootXI V18 iOS port — 28/10/2026

Outputs:

- `D:\Efootxi2027-iOS\out\Efootxi-China-V18-Goc.ipa`
- `D:\Efootxi2027-iOS\out\Efootxi-China-V18-Buff.ipa`
- `D:\Efootxi2027-Online\out\Efootxi-Online-PRIVATE-V18-Buff.ipa`

Each IPA is based on its matching current V17 IPA. The executable, dylib, other features and private online settings are retained byte for byte. The application bundle identifier is retained; the display name gains V18. Inputs, existing V17 IPAs and active legacy build sources are preserved.

The V18 sources and data are staged separately under `D:\Efootxi2027-iOS\review\v18-port-20261028\prepared`. The before/ directory stores snapshots of the baseline inputs. This keeps the existing V17 workflow usable and makes the V18 result independently inspectable.

## Build steps

Use CPython 3.12. This machine's working bundled runtime is:

`python` (CPython 3.12+)

Local dependencies `cityhash`, `texture2ddecoder`, `capstone` and `msgpack` are isolated in the review folder's `deps/`. Pillow and cryptography come from the bundled runtime.

1. `inspect_protected.py`: authenticated decryption and recursive static inspection of the downloaded APK's Python payloads. No donor Python code is executed/imported.
2. `extract_card_profiles.py`: a literal-only interpreter recovers the nine E227 profiles and reproduces the reviewed skill/style corrections, including cap 33 and actual boosters.
3. `prepare_v18.py`: additive CPK merge preserving existing rows; unique iOS card IDs; native face mapping checked against the Android binding records; six new face sets; nine exact variation meshes; 18 portraits and 27 card-background layers; Live Update revision 2026102801; pool title V18.
4. `test_port.py`: dependency closure, migration on disposable SQLite copies, existing ownership retention, idempotency and Live Update version/cipher checks.
5. `test_new_cards.py`: train all nine cards in both original/buff variants, verify login/list/match projection, preserve ten skills and boosters, record the staged-file hashes.
6. `build_ipas.py`: checks the tested hashes, copies matching V17 IPAs, adds/replaces only the declared files, validates all archive CRCs, validates all 130 active Live Update file hashes, verifies unchanged executable/dylib and publishes SHA-256 sidecars.

The build intentionally refuses to overwrite an existing V18 output. Keep released files and use a new output name for later iterations. The prepared input snapshots must remain consistent with the tested hashes.

The Goc variant follows the existing iOS balance convention: native base rating capped at 89, Stamina 99. Buff applies the existing iOS power formula. The old 97 legend definitions are preserved exactly; V18 adds nine, for a total of 106. The goalkeeper profile is scaled across GK abilities when applying the original-rating cap, and Yashin's style pair uses the established iOS convention `[17, 0]`.

The Quả bóng vàng request was checked in all 120 authenticated payloads, recursively including embedded marshal code. V18 has no new verified ceremony or award skill; the only matches are existing field-name aliases in assemble_gate_player/gate_logic. My League/Master League payload hashes are unchanged from V17.1. No new award behavior is fabricated.

No signing, phone installation or on-device match testing is performed by these scripts. Existing base game data is still required, as with the V17 inputs.
