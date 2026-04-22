# Agent Conventions

## Encoding

- Write and save source files as UTF-8.
- Do not introduce mixed encodings or mojibake into JavaScript, Python, markdown, or JSON files.
- If a file already contains corrupted text, normalize it before adding new changes.
- Prefer ASCII for new UI copy when the repository has repeated encoding issues, unless the file already uses a stable locale string set.

## Editing

- Keep changes small and localized.
- Verify syntax after bulk text edits.
- If a file repeatedly fails syntax checks due to encoding damage, restore it from the last known-good revision and reapply the intended change.
