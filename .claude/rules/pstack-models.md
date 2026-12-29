# pstack model configuration. One line per role. Overrides model names inside pstack skills.
# `<model> <effort>` is the Agent tool's model and effort. `inherit-parent`: omit both.
# Two-seat panels at medium effort keep Claude usage low. Raise a role only for the hardest work.
# defaults: 3
# budget: small (medium)
feature, refactoring: inherit-parent
bug-fix: inherit-parent
perf-issue: inherit-parent
hillclimb: inherit-parent
judgment and prose: inherit-parent
arena runners: opus medium, sonnet medium
arena cross-judge pool: inherit-parent
swarm workers: sonnet medium
interrogate reviewers: opus medium, sonnet medium
