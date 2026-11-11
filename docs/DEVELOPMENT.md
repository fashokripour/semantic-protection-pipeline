# Development guide

## Add a provider

1. Implement `LLMProvider` in `app/providers/base.py`.
2. Register it in `app/providers/registry.py`.
3. Add provider settings to `config.yaml`.
4. Add unit tests using a fake transport.

## Add or edit an agent skill

Skills are Markdown files in `app/skills/<agent>/`. The configured skill names map to files with the same name and `.md` extension. Keep skills focused, test behavior changes, and avoid placing secrets or customer data in skill files.

## Add a model

Add or change the `model` field under the relevant agent in `config.yaml`. Different agents can use different providers and models without changing their Python classes.

## API compatibility

The current chat UI is a static client of the `/api/v1` endpoints. Keep the API schemas stable when replacing the UI with React, Vue, or another frontend.

## Test strategy

- Unit tests: parsing, provider contracts, memory scoping, and retry logic.
- Integration tests: full pipeline with deterministic fake agents.
- Future E2E tests: browser automation against the static UI and API.
