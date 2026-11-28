# Hardware and environment

| Field | Value |
|---|---|
| CPU | host, 32 threads |
| RAM | 121 GB |
| GPU | none |
| Python | 3.13 |
| Lockfile | web/backend/uv.lock |
| Container | none — run on the host; Postgres in pgvector/pgvector:pg17 |
| Total wall clock | 28 s |

## Where the time went

A per-stage breakdown when one stage dominates. Knowing that 90% of a run is one
embedding pass is what tells the next person which knob is worth turning.

## Anything about the hardware that affects the claim

CPU vs GPU, matched or unmatched compute against a baseline, memory limits that
forced a smaller batch size.
