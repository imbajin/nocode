# HugeGraph Release Engineering Handoff

Reusable reference for HugeGraph release operators and AI assistants (example artifacts use `1.8.0`). No RC is declared frozen here. Actual vote, signature, and cleanup permissions come from a human, with no automatic releases and no inferred authorization.

## 1. Architecture and Security Boundary

| Entrypoint | Role | Credentials |
| --- | --- | --- |
| Component publishers (`imbajin/nocode`) | Build, sign, and upload per component. Check source version/SHA, Maven upload target (`apache.releases.https`), and selected SDK origins. | `GPG_PRIVATE_KEY`, `M2_SETTINGS`, `RELEASE_USERNAME`, `RELEASE_PASSWORD` stay in `imbajin/nocode` only. |
| `check-publisher.yml` (`imbajin/nocode`) | Independent PR/push regression checks (`actionlint`, `shellcheck`, local Maven deploy, local SVN migration). Never invoked by publishing and does not validate candidate packages. | None. |
| [validate-release.yml](https://github.com/apache/hugegraph-doc/blob/master/.github/workflows/validate-release.yml) | Public validation of signatures, SHA512, contents/licensing, source rebuilds, and Server/Toolchain runtime behavior. AI and Computer require their own repository tests. | Public keys only, no publishing credentials. |
| `Release SVN Packages` (`imbajin/nocode`) | Post-vote atomic move from `dev/hugegraph/<VERSION>` to `release/hugegraph/<VERSION>`, optional KEYS copy, opt-in old-version removal. Never used for RC upload. | Release manager SVN credentials. |

- Maven deploy runs per module (`deployAtEnd=false`) so deferred queues are not silently dropped under Apache parent 23 / deploy plugin 2.8.2. A later reactor failure can leave a partial staging repo.
- `deploy_maven` defaults to `true` (Server, Toolchain, Computer). `deploy_svn` and `make_staging_public` default to `false`. AI has only `deploy_svn`. For Maven-based components, explicitly setting both `deploy_maven=false` and `deploy_svn=false` runs an unsigned build without private credentials.
- `make_staging_public=true` opens a dedicated staging repo, deploys to that ID, closes it (polling every 15s, 5m deadline), and skips close on upload failure with no automatic deletion.
- SVN upload uses each source repo's `apache-release.sh` with a local `release-<VERSION>` branch bound to the checked-out SHA. Server applies a glob fix in a temporary script, and AI strips tracing from a temporary copy. Neither creates a remote branch.
- Candidate counts vary by release (do not hard-code 8 packages). Example 1.8.0 has 6 candidate artifacts (18 SVN files: Server source/binary, Toolchain source/binary, Computer source, AI source).

## 2. Critical Path and Safe Parallelization

The following is the operator's observed ordering, with Computer's underlying dependencies shown. Computer currently resolves through the staging group rather than receiving individual repository URLs:

```text
AI (SVN source only)  ----------------------------------------------->
Server (close stage) -> Toolchain (pins Server stage) -> Computer (consumes Server + Toolchain) -> Doc validation
```

- **Safe parallelism today:** Run AI concurrently with Server (or any stage), since AI has no Maven staging dependency.
- **Prerequisites before parallelizing Computer:** Both Server and Toolchain closed staging repositories (or pinned immutable origins) must exist and be explicitly passed and verified. Using the broad staging group risks mixed artifacts.
- **Historical evidence (2026-12-30):** Public staging group vs closed repos `1171`/`1172` differed by `20`/`75`/`110` classes in `common`/`client`/`loader`, and Computer's dependency origin was unverified ([52814029242](https://github.com/hugegraph/hugegraph-doc/actions/runs/52814029242)).
- **Proposed resumability and idempotency:** A future orchestrator could identify runs by `(component, full_sha, version, upstream_stage_ids)` and inspect existing uploads before retrying. Current workflows do not do this automatically. Record exact full SHAs and concrete staging URLs (never broad group URLs). Public Nexus listings may omit open or private staging repos, so absence from a listing does not mean none exist.

## 3. Implemented PRs vs Future Proposals

| Category | Item | Reference | Scope and caveat |
| --- | --- | --- | --- |
| Merged | Staging receipt artifact | [nocode#7](https://github.com/imbajin/nocode/pull/7) | Saves created staging repo ID as an artifact on ordinary failures. Lost start response, force cancel, or runner loss can still omit a receipt. |
| Merged | Read-only state snapshot | [nocode#8](https://github.com/imbajin/nocode/pull/8) | Public JSON snapshot of refs, pinned SVN revision entries, and publicly visible staging IDs. Not atomic across services and may omit open/private Nexus repos. |
| PR (implemented on branch) | Optional Toolchain preflight skip | [nocode#9](https://github.com/imbajin/nocode/pull/9) | `run_preflight=false` skips duplicate unsigned build only when `deploy_maven=true`. Default stays `true`. No-publish run [52940930535](https://github.com/imbajin/nocode/actions/runs/52940930535) (2026-12-31) passed with preflight still forced on. Signed upload with `run_preflight=false` is untested. |
| Merged | AI 4 empty directories | [hugegraph-ai#507](https://github.com/apache/hugegraph-ai/pull/507) | Fixes empty directory entries demonstrated in AI archive checks. |
| PR (fix for demonstrated issue) | Doc SDK validation fix | [hugegraph-doc#608](https://github.com/apache/hugegraph-doc/pull/608) | SDK validation fix PR opened after [52940408292](https://github.com/hugegraph/hugegraph-doc/actions/runs/52940408292) failed with missing loader distribution. |
| Proposal (not implemented) | Computer staging pinning | None yet | Pin and verify both Server and Toolchain closed staging repos for Computer builds to eliminate group drift. |
| Proposal (not implemented) | Reusable state/receipt orchestration | None yet | Consume per-component receipts automatically to skip verified steps on resume and run AI alongside the Maven critical path. |

## 4. Historical Timing Evidence and Estimates

All timings below are historical observations from rehearsal logs, not SLA guarantees.

- **2026-12-31 rehearsal:** Server [52933281022](https://github.com/imbajin/nocode/actions/runs/52933281022) (approximately `20m`, stage `1177`), Toolchain [52935987997](https://github.com/imbajin/nocode/actions/runs/52935987997) (approximately `19m`, preflight `9m51s`, stage `1178`), Computer [52938747040](https://github.com/imbajin/nocode/actions/runs/52938747040) (approximately `6m`, stage `1179`), AI [52933280834](https://github.com/imbajin/nocode/actions/runs/52933280834) (SVN only). Serial Server -> Toolchain -> Computer wall time: approximately `46m`.
- **2026-12-30 rehearsal:** Server `17m21s` (upload to done), Toolchain `17m52s` (preflight `9m09s`), Computer `5m40s`, Doc [52814029242](https://github.com/hugegraph/hugegraph-doc/actions/runs/52814029242) attempt 1 `34m59s` and macOS retry `14m59s`.
- **Other 2026-12-31 evidence:** Doc RC [52939663748](https://github.com/hugegraph/hugegraph-doc/actions/runs/52939663748) ended `failure` (all three platforms failed on four empty AI archive directories). Prevalidation [52940408292](https://github.com/hugegraph/hugegraph-doc/actions/runs/52940408292) took `14m52s` (Server `04:22`, Toolchain `07:54`, `65` tests `18.628s`, `PASS: 5 SDK coordinates resolved from selected staging`, then failed `Expected one loader distribution`). No-publish Toolchain CI [52940930535](https://github.com/imbajin/nocode/actions/runs/52940930535) took approximately `11m`, including a `9m12s` preflight. PR #608 Linux prevalidation [52943465937](https://github.com/hugegraph/hugegraph-doc/actions/runs/52943465937) passed, including source and binary runtime checks, with four manual review warnings. It checked six SDK coordinates and did not verify RC downloads or signatures.
- **Estimate (unverified):** Skipping Toolchain preflight (`run_preflight=false`) targets saving `9m-10m` on the critical path (`~45m` -> `~35m-36m` serial). Tradeoff: opening Nexus staging before compilation can leave an empty or partial open repo on failure.

## 5. Demonstrated Issues and Validation Suggestions

Validation checks and manual review remain independent: automated checks (`VALIDSIG`, `SHA512`, build, SDK origin, archive structure) never replace manual review of licensing/notice/image findings (`WARN`), and manual review never substitutes for missing automated coverage. A cancelled or unallocated platform runner (such as `macos-latest` in [52814029242](https://github.com/hugegraph/hugegraph-doc/actions/runs/52814029242)) means **missing coverage**, not pass.

- **Demonstrated — AI empty directories:** Archive inspection found 4 empty directories (addressed in [hugegraph-ai#507](https://github.com/apache/hugegraph-ai/pull/507)). Suggestion: check AI source archives for empty directories during AI repo/release checks.
- **Demonstrated — source-prevalidation missing distribution:** [52940408292](https://github.com/hugegraph/hugegraph-doc/actions/runs/52940408292) resolved 5 SDK coordinates from selected staging and built both Server and Toolchain, then failed expecting an extracted `apache-hugegraph-toolchain-<VERSION>` directory (followed by [hugegraph-doc#608](https://github.com/apache/hugegraph-doc/pull/608)). Suggestion: run `source-prevalidation` against the exact target layout whenever changing Doc packaging or SDK scripts.
- **Useful validation suggestions:**
  - Verify deployed binary tarballs and Maven origins for both Server and Toolchain before relying on `run_preflight=false` in a signed upload.
  - Pin and hash-compare concrete Server and Toolchain staging repos when validating Computer, rather than using the public staging group.
  - Keep `FAIL` vs `WARN` distinct in evidence summaries (e.g., Hubble frontend license review entries and source image counts in [52814029242](https://github.com/hugegraph/hugegraph-doc/actions/runs/52814029242)).
  - Re-run only missing/unallocated platform jobs (e.g., macOS ARM64) instead of re-running passing Linux jobs.
  - Run AI and Computer repository tests separately, because Doc validation covers runtime only for Server and Toolchain.

## 6. Reproducible `gh` Handoff Templates (No Secrets)

Doc workflow docs link `apache/hugegraph-doc`, while historical dispatches used `hugegraph/hugegraph-doc`. Confirm `<DOC_REPO>` before running. Never expose credentials in commands or logs. A branch can move between the SHA check and dispatch, so compare the resulting run's `head_sha` with the intended SHA before relying on its result.

```bash
# Public read-only status checks (use explicit run IDs)
gh api "repos/<PUBLISHER_REPO>/actions/runs/<RUN_ID>" --jq '{id: .id, status: .status, conclusion: .conclusion, html_url: .html_url}'
gh api "repos/<DOC_REPO>/actions/runs/<RUN_ID>" --jq '{id: .id, status: .status, conclusion: .conclusion, html_url: .html_url}'
svn ls -v --non-interactive --no-auth-cache "https://dist.apache.org/repos/dist/dev/hugegraph/<VERSION>/"

# Dispatch Doc validation (pin exact full Doc SHA and concrete Server stage ID)
actual_sha=$(gh api "repos/<DOC_REPO>/commits/<DOC_REF>" --jq .sha)
test "$actual_sha" = "<DOC_SHA>"
gh api -X POST "repos/<DOC_REPO>/actions/workflows/validate-release.yml/dispatches" \
  -f "ref=<DOC_REF>" -F return_run_details=true \
  -f 'inputs[mode]=rc' -f "inputs[release_version]=<VERSION>" -f "inputs[release_year]=<YEAR>" \
  -f "inputs[svn_path]=<SVN_PATH>" -f "inputs[optional_components]=<OPTIONAL_COMPONENTS>" \
  -f "inputs[gpg_user]=<GPG_FPR>" \
  -f "inputs[staging_repository]=https://repository.apache.org/content/repositories/<SERVER_STAGE_ID>/" \
  -f 'inputs[all_platforms]=true'
```

Handoff fields to include per round: component full SHAs (noting whether frozen), concrete staging IDs/URLs (plus upstream IDs consumed by Toolchain and Computer), observed SVN revision and actual artifact count, public GPG fingerprint, validator repo/SHA/per-platform status (missing vs fail vs pass), and separated `WARN` vs `FAIL` evidence.
