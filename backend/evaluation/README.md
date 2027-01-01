# Evaluation boundary — integration Step A (development only)

This package separates the provider-neutral evaluation pipeline from private,
versioned motion policies. It is **not yet wired to Django views, jobs, STT,
databases or any real AI endpoint**. No existing attempt behavior is changed.

## Run the offline tests from the repository root

```powershell
python -m unittest discover -s backend/evaluation/tests -v
```

No dependency installation, API credentials, or external requests are needed.
Tests use wholly synthetic policies and replies, not instructor/course materials.

## Interfaces

- `EvaluationInput`: server-provided motion + rubric version, level, original
  transcript, feedback language and trusted recording diagnostics. Do not take
  trusted recorder metadata from free-form transcript text or learner input.
- `MotionRegistry`: explicitly register vetted runtime policies by motion and
  version. The private loader must check a separately pinned manifest digest
  and all enclosed runtime files before registration. No implicit fallback.
- `MotionPolicy`: implement preflight, evidence request/validation, grade
  request/validation, count request and deterministic finalization. Actual
  motion rules, prompts, and calibration materials are separately distributed
  by the authorized owner, not in this public repository.
- `EvaluationEngine`: validate input, run stages through the injected
  server-owned provider, and recompute the aggregate from validated,
  already-calibrated criteria and trusted quality/repetition ceilings. The
  default provider is disabled. No retry is performed by this layer.
- `EvaluationOutcome.learner_result()`: returns payload only for completed,
  display-ready evaluation. Internal diagnostics may have a number even when
  a result is deferred; never persist or display that diagnostic as a result.

The five criterion weights mirror the existing public practice rubric. A
verified policy must supply the grade and caps according to its own approved
rules, not raw values from a model/client. The final aggregate is computed
with integer half-up rounding and a single minimum of both caps. Unknown
motion/rubric versions, invalid results, provider errors and review states do
not create learner results. The cutoff rule is based on trusted recording
metadata. A normal new evaluation has three text-stage calls; preflight or
stage failure may use fewer.

## Next integration step (not enabled here)

Implement the server-owned provider + Django service adapter under the
existing attempt lifecycle, including `attempts.start`, `attempts.send` on
each external operation, and `attempts.save_result`. The version-specific
save path must reproduce the engine's verified ceilings and never trust a
client overall score. Keep legacy result versions unchanged. Define and
migrate transcript/feedback/defer fields with team review. Preserve
consent checks, run number/idempotency, account deletion and timeout guards.
No member data or operational use before institutional/provider authorization,
region checks, independent quality/safety validation and CI acceptance.

The source package, manifest digest and replay fixtures for the selected
private motion policy travel through an authorized private handoff only.
Never add them, real transcripts, experts' labels, raw model responses,
credentials, or local private handoff ZIPs to Git.
