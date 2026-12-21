# FX: self-test rules

The base rules that the `checklib.py` and `rendered-check.py` self-tests read
through `checklib.use_self_test_rules()`. They are frozen, so a change to
`standards/rules/` cannot fail a case. `contrast.md` holds the one lint rule.

| Control | Rule | Check | Tier |
| --- | --- | --- | --- |
| FX-1 | `WR-1a` Form controls have a name | judged | L0 |
| | `WR-1b` Roles have their required attributes | judged | L0 |
| | `WR-1c` ARIA attributes are valid | judged | L0 |
| | `WU-1b` The page declares its language | judged | L0 |
| FX-2 | `WO-18a` Targets meet the minimum size | judged | L1 |
| | `WO-7a` A skip link comes first | judged | L1 |
| | `WO-8a` The page has a title | judged | L1 |
| | `WP-1a` Non-text content has a text alternative | judged | L1 |
| | `WP-6a` Lists and headings are marked up correctly | judged | L1 |
| | `A11Y-5a` Nothing moves under reduced motion | judged | L1 |
| | `CMP-13a` Cards carry no side-tab border | judged | L1 |
| | `TYP-7a` Adjacent text sizes differ by the ratio | judged | L2 |
| | `WP-5a` Retired | retired | |
