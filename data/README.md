# data/ (runtime state, not version-controlled)

Created by the pipeline. Nothing in this folder is committed.

| Path | Contents |
| --- | --- |
| `landing/mendeley_27x8mjm8k4_v1/` | Immutable source CSVs retrieved from the Mendeley Data API, verified by SHA-256, plus `_manifest.json` (provenance and batch id) |
| `lakehouse/{bronze,silver,gold,ops}/` | Delta Lake tables written by Spark |
| `logs/pipeline.jsonl` | Structured JSON run logs |

The source data is licensed CC BY 4.0 (Smith, 2026, doi:10.17632/27x8mjm8k4.1). It is retrieved
automatically rather than redistributed in the repository.
