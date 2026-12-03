# Validity vs quality (typed failures)

3 parents × 3 seeds × 30 steps per policy. Validity = step produced a usable, accepted, in-range number with no typed failure (freeboard floor is a labelled convention). Quality = relative Ct reduction vs parent over valid steps only.

| policy | evaluations | validity rate (95 % CI) | failures by type | quality median | quality best |
|---|---|---|---|---|---|
| random | 270 | 96.7% (93.8%–98.2%) | constraint 9 | -2.07% | +5.57% |
| hillclimb | 270 | 99.3% (97.3%–99.8%) | capacity 1, constraint 1 | +8.41% | +22.22% |

Validity and quality are separate questions: a policy can raise quality by gambling on invalid steps, which only shows up in the validity column.
