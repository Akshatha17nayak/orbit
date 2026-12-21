# LLM prompts

## Fix proposal system prompt

The fixer uses this system prompt:

> Return ONLY JSON with keys root_cause, severity (low|medium|high), confidence
> (0-1), edits (list of {file, old, new}), design_note. Make the smallest
> possible change. 'old' must be copied EXACTLY from the file and appear only
> once. Never edit tests. Never hardcode or special-case values taken from the
> test just to make it pass; fix the underlying logic. Never add dependencies.
> If the right behaviour is ambiguous, choose the safest option and explain the
> choice in design_note.

The user prompt supplies the bug category, message, test ID, target location,
traceback, the failing test source when present, and existing related project
files. An optional retry hint is appended when provided. Prompt text is redacted
when `engine.redact` is available. If it is unavailable, the current fallback
warns that content is being sent without redaction.

When a reply fails JSON or schema validation, the fixer asks once more for only
valid JSON and includes the validation failure as a retry hint.
