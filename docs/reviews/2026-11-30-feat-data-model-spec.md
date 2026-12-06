# Review, feat/data-model-spec, 2026-11-30

**Reviewed by**: opencode/big-pickle (degraded same model review; fresh model review could not run because the account had no available reviewer credits)
**Scope**: 10 changed files, branch vs main
**Verdict**: Approve with nits

## Summary
This change finishes the data model slice by fixing the gaps found during verification. It makes reader defaults real, reuses an existing config version when the config hash matches, links a position to its real open event, and redacts secrets from raw text and nested payloads before they are stored. The code gates pass and the recorded verification steps now pass.

## Minor
### 🟡 Redaction depends on pattern coverage, `src/cryptomus_ai/domain/data_model.py:35`
**Problem**: Secret redaction now catches more key names and free text forms, but it still works by pattern matching.
**Why it matters**: A new secret shape that does not match these patterns could be stored in a raw payload or error string.
**Suggested fix**: Keep the database scan test for new secret cases and extend the patterns when a new provider or payload shape appears.

### 🟡 Duplicate config reuse keeps the original row, `src/cryptomus_ai/infrastructure/store.py:286`
**Problem**: When the same config hash appears again, the store returns the existing config version and records a duplicate audit event.
**Why it matters**: This matches the chosen behavior, but callers must not expect a new config version id for the same settings.
**Suggested fix**: Keep this contract visible in tests and in any future admin view that lists config versions.

## Nits
- ⚪ `src/cryptomus_ai/application/data_model_service.py:201`, claim error redaction is applied in the service, which is good defense. The store still accepts raw error text, so future callers should use the service path.

## Strengths
- The fixes are small and map directly to the failed verification evidence.
- Regression tests cover the exact failure modes, including a database scan for leaked secrets.

## Test coverage
Test signal is configured. The changed logic is covered by focused regression tests and the full pytest suite passed. A fresh model review did not run in this environment, so this review does not provide cross model assurance.
