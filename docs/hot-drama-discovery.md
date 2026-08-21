# Hot Drama Discovery

## Architecture

The discovery system is separated from drama analysis:

```text
DiscoverySource -> DiscoveryAgent -> DramaCandidate -> DramaNormalizer
  -> DramaSourceSignal -> HotScoreCalculator -> ResearchQueueService
```

It never downloads videos, bypasses access controls, or scrapes private/authenticated/paid content.

## Data flow

1. A `DiscoverySource` returns public `DramaCandidate` records and `DramaSourceSignal` evidence.
2. `DramaNormalizer` deterministically canonicalizes titles for duplicate detection.
3. Source evidence is preserved in `drama_source_signals`.
4. `HotScoreCalculator` computes deterministic component scores and final `hot_score`.
5. `ResearchQueueService` creates or updates queue items without dropping historical scores.

## Source adapter interface

A source exposes:

- `source_name`
- `source_type`
- `public_url`
- `discover()`
- `collect_signals()`

`ManualDiscoverySource` is used for tests/local validation. `WebSearchDiscoverySource` is a safe public-search extension point. `RedNoteDiscoverySource` and `DouyinDiscoverySource` are placeholders requiring approved public APIs or authorized exports.

## Scoring formula

All components are normalized to 0-100:

```text
hot_score =
  0.30 * absolute_popularity_score +
  0.25 * growth_score +
  0.20 * ranking_score +
  0.10 * freshness_score +
  0.10 * cross_platform_score +
  0.05 * discussion_score
```

The result is rounded to two decimal places.

## Queue lifecycle

Supported statuses:

- `DISCOVERED`
- `QUEUED`
- `ANALYZING`
- `COMPLETED`
- `REJECTED`

Initial priorities:

- `P0`: hot_score >= 90
- `P1`: 80 <= hot_score < 90
- `P2`: 70 <= hot_score < 80
- `P3`: hot_score < 70

Thresholds are configurable with `HOT_SCORE_P0_THRESHOLD`, `HOT_SCORE_P1_THRESHOLD`, and `HOT_SCORE_P2_THRESHOLD`.

## Limitations

- No authenticated/private/paid sources are collected.
- RedNote and Douyin adapters are placeholders only.
- Browser automation and anti-bot bypasses are intentionally not implemented.
- CLI database-backed commands are scaffolded; full operational wiring can be added later.

## Adding a new source

Implement the `DiscoverySource` interface, return public candidates and source signals, and ensure the adapter does not require secrets or private user data in logs.
