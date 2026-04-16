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

## Quick Start Checklist

1. Decide the layer: protocol, normalization, LLM client, engine, conversation, or API.
2. Write the smallest failing test for that layer.
3. Keep the contract stable and preserve trace fields.
4. Verify the state flow if the change touches conversation or archive behavior.
5. Run the smallest relevant pytest slice.
6. Do not use manual confirmation as a replacement for automated tests.

## Dependencies

- Python ^3.10, managed with Poetry
- ChromaDB for vector storage
- OpenAI-compatible AI providers
- Confluence API for document ingestion
