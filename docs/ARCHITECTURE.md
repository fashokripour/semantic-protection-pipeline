# Architecture

## Component boundaries

- `Agent`: business behavior for one pipeline stage.
- `LLMProvider`: transport abstraction for a model endpoint.
- `ProviderRegistry`: resolves the provider configured for each agent.
- `PipelineOrchestrator`: controls retries, data flow, persistence, and terminal states.
- `MemoryRepository`: stores user-wide and chat-specific memory independently.
- `FastAPI`: transport/UI boundary; it does not implement agent logic.

## Data flow and trust boundaries

```text
Browser
  -> FastAPI
  -> Orchestrator
      -> Agent 1 (original prompt + scoped memory + skills)
      -> Agent 2 (transformed prompt + rationale + risk-focused memory)
          -> Reject: feedback to Agent 1, bounded retry
          -> Accept:
              -> Agent 3 (transformed prompt only)
              -> Agent 4 (original + transformed + rationale + solver answer)
  -> SQLite persistence
  -> Browser
```

Agent 3 is intentionally isolated from the original prompt and Agent 1's rationale. Do not pass shared context objects wholesale between agents.

## Retry semantics

`max_rewrite_attempts: 3` means at most three *additional* transformations after the first transformation. The total number of transformation/judge cycles can therefore be four. If all are rejected, the run becomes `blocked`; Agent 3 and Agent 4 are not called.

## Judge score

The Judge returns `leakage_probability` in [0, 100]. This is a model-generated risk estimate. `score < threshold` is accepted; `score >= threshold` is rejected. Missing, malformed, or unparseable scores fail closed.

## Memory scopes

- `user`: reusable, non-sensitive preferences/interaction context shared across chats for a user.
- `chat`: context limited to one conversation.
- `both`: repository reads both scopes and writes agent execution notes to chat scope by default. Avoid placing original confidential content into long-lived user memory.

The initial implementation stores compact execution summaries in chat memory. The complete prompt, rationale, decisions, and outputs are stored in `agent_attempts` for auditability.

## Reconstruction constraints

Agent 4 receives the original prompt, transformed prompt, transformation record, and solver answer. Its system prompt explicitly limits it to mapping the solver answer back through the transformation record. It must mark unsupported details rather than fabricate them. LLM instruction-following is not a deterministic security boundary.

## Sensitive-data exposure by agent

Agent 2 compares the original prompt with the transformed prompt, as required by the workflow. Therefore Agent 2's provider can see the original sensitive prompt. In a real privacy deployment, configure the Judge to use a local model or a provider explicitly approved to process the original data. Agent 3 is the external solver boundary and receives only the transformed prompt. Agent 4 also receives the original prompt and must therefore run in a trusted environment/provider.
