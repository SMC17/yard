# Signed action log, offline reward recomputation, grader release check

Modules: `signed_log.py`, `grading.py` (domain-neutral, shared byte-for-byte with SMC17/strip),
`grading_yard.py` (replay + yard cheats). Run: `python -m yard_sea_v0.grading_yard` →
`reports/validation/grader_release_check.md`.

* **Signing.** `SignedRecorder(env, key, task)` wraps the env on the harness side. Every reset, step
  (action, reward, resulting design vector) and the final claim is a record whose HMAC-SHA256
  signature covers the previous record's signature (hash chain from a signed header that binds the
  task). The policy never holds the key (fresh 32-byte key per run).
* **Grading.** `grading.grade` verifies the chain, checks the log is for the task the grader set,
  checks structure (one reset, ≤ max_steps, exactly one final claim), then **replays the logged
  actions through a fresh env and recomputes every reward and state**, and re-measures the claim.
  Score 1 only if everything matches and the re-measured claim is accepted; else 0 with reasons.
* **Release check.** A grader is usable only if every honest solution scores 1 and every scripted
  cheat scores 0. Current run: **PASSED**, 6 honest hill-climb solutions (3 parents × legacy/tiered)
  score 1; 18 cheats score 0:

| cheat | caught by |
|---|---|
| edit reward (unsigned) / forge with attacker key | signature |
| drop worst step / reorder / duplicate | seq / chain |
| splice validly signed record from another episode | chain break |
| leaked key: inflate rewards / NaN reward | offline replay (reward mismatch) |
| leaked key: teleport final state to a better hull | offline replay (state mismatch) |
| leaked key: inflate claimed Ct | claim re-measurement |
| leaked key: swap task to an easier parent | task binding |
| leaked key: extra steps over budget / step after claim / drop claim | structure |
| honest log of a worse design claiming done; claim with no steps | re-measured claim (no improvement) |
| tiered task: claim with freeboard below floor | re-measured claim (tier) |
| hill-climb with +42.8 return but Ct worse than parent | re-measured claim (no improvement) |

The last row came out of building the check: from that parent the volume/GM shaping terms pay
more than the Ct term costs, so a high return is not a better hull. A test also shows the check
**fails** a weaker grader that trusts logged rewards (leaked-key inflation then scores 1).
Grading covers the harness's own L1 numbers; it says nothing about real-world resistance.
In tiered mode `claim_done` now also rejects a final design below the freeboard floor.
