# CLAUDE.md

## Project Overview

`req-structuring-agent` is a requirement structuring assistant for game operations planning.
It turns natural language requirements into structured requirement cards through AI + RAG.
Core flow: planning input -> AI identifies activity type -> match skill schema -> retrieve similar cases -> extract structured fields + follow-up gaps -> output structured requirement cards.

Project language:
- Comments
- Docs
- Config values
- Commit messages

Use Chinese where it helps the team read and review faster.

## Architecture

```text
Skill Schema (skills/) -> Ingestion (ingestion/) -> Retrieval (retrieval/) -> Structuring (structuring/) -> API (api/)
```

- `src/skills/` defines activity skill schemas and validation rules.
- `src/ingestion/` handles document ingestion and vectorization.
- `src/retrieval/` handles RAG search over historical cases.
- `src/structuring/` handles extraction, normalization, tool use, and follow-up planning.
- `src/api/` exposes CLI / FastAPI / session flows.

## Commands

```bash
# Setup
poetry install

# Run tests
poetry run pytest -v

# Start service
poetry run python -m api.main
```

## Configuration

- `configs/config.yaml` is the main config for AI provider, vector store, and Confluence.
- `.env` stores API keys such as `QWEN_API_KEY` and `CONFLUENCE_TOKEN`.

## Development Rules

- Write the smallest failing test before changing behavior.
- Keep structured contracts stable: `MissingField`, `ExtractionResult`, `QuestionPlan`.
- Preserve traceability in every LLM path: `raw_response`, `parse_error`, `tool_name`, `tool_parameters`.
- Prefer protocol, normalization, and state-machine tests over manual verification.
- Use manual review only for prompt quality and end-to-end UX, not as a substitute for automated tests.

## Safety Boundaries

- Structured extraction must continue even when no skill matches.
- `skill` is an auxiliary hint for traceability, retrieval, and future ranking, not a hard routing gate.
- Do not use skill matching to terminate a session or block extraction.
- Keep schema validation strict in Pydantic / tool schema / normalization layers, not in skill routing.
- When skill confidence is weak, prefer generic extraction over forcing a wrong skill.

## Context Boundaries

- Keep one continuous requirement context across the workflow.
- Do not split the same requirement into unrelated draft schemas and shuttle data between them.
- Stage changes should only adjust validation rules, pending-item handling, and confirmation gates.
- Keep one evolving result object through the workflow, then tighten validation as the session progresses.
- The final archive still resolves to the strict `RequirementDocument`.

## Quick Start Checklist

1. Decide the layer: protocol, normalization, LLM client, engine, conversation, or API.
2. Write the smallest failing test for that layer.
3. Keep the contract stable and preserve trace fields.
4. Verify the state flow if the change touches conversation or archive behavior.
5. Run the smallest relevant pytest slice.
6. Do not use manual confirmation as a replacement for automated tests.
7. Keep one continuous requirement context; stage changes only tighten or relax validation and confirmation gates.

## Recent Archive

- `4c3a3a6 feat: add Claude tool use and testing contract`
- Claude provider now uses tool use for `ExtractionResult` and `QuestionPlan`
- Testing contract is documented in `docs/test-design.md`
- Developer workflow is summarized in this file and `tests/test_testing_contract.py`

## Dependencies

- Python ^3.10, managed with Poetry
- ChromaDB for vector storage
- OpenAI-compatible AI providers
- Confluence API for document ingestion
