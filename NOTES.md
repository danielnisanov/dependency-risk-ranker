# Notes

Temporary work log. It becomes `HOW_I_BUILT_IT.md` before submission.

**All attribution is provisional until I review it.** me = the author. Claude = proposed by Claude.
Review = review notes I supplied, partly written with ChatGPT. Approving a proposal does not make it mine.

## Decisions

| Decision | Why | Proposed by |
|---|---|---|
| Save a baseline snapshot instead of recomputing it | Results stay deterministic over time | me |
| Refresh the data periodically | A run a year from now should not rely on old data | me |
| Account for the target, Python 3.12 on Linux | Required by the assignment | raised by me |
| Freeze the 40 packages and the reference time too | Otherwise scores still drift | Claude |
| Separate `fetch` and offline `score`; dated snapshots; manual refresh | Reproducible and simple | Claude |
| Target environment in configuration; glibc 2.28 | The assignment does not specify it; 2.28 is an assumption | Review (configuration), Claude (glibc) |
| Do not claim to know what pip installs; use a metadata-based candidate | Needs a full dependency resolver | Review |
| Separate LER, EC and RC | The baseline has no requirements | Review |
| Stable first, pre-release as fallback, separately for LER, EC and RC | Closer to pip, and no package is dropped | Review |
| Explain why newer versions were rejected | The same lag can have different causes | me, to be confirmed |
| Four signals, of which Yanked Ratio is a candidate | Few, reliable and explainable | Claude and Review |
| Dependency risk is not scored, and dependencies are not counted | A count says nothing about quality | Review and Claude |
| No candidate and known vulnerabilities are critical findings, separate from the score | An average must not hide them | Review |
| Missing data is N/A or unknown, and failures are never incompatibility | A data problem is not a risk signal | Review |
| Malformed data never hides a valid vulnerability or a signal that can still be computed | Keep what is reliable | Claude |
| Merge versions that are equal under PEP 440 | `pillow` listed one pre-release twice | Claude found it, Review decided |
| Scored signals never depend on the requirement | The baseline comparison must be fair | Review |
| Standard library only for fetching; one file per package is the checkpoint | No extra dependency or database | Claude |
| The 40 stay in the baseline; lists are merged only to avoid duplicate requests | The assignment defines the baseline | Claude, refined by Review |
| Wide compact snapshot (about 38 MB estimated), raw data local | The model can change without a new fetch | Claude |
| `IN_PROGRESS`, `COMPLETE`, `PARTIAL`, with explicit partial finalization | A few failures must not block all the data | Review (rejected Claude's all-or-nothing rule) |
| Resume within 24 hours; a stopped run can always be finalized as `PARTIAL` | One period, without losing data | Claude (limit), Review (finalizing) |
| Stored files, not the recorded state, decide what a snapshot contains | The manifest must match the data | Review |
| `--restart` asks before deleting | Protects collected data | Review |

## Division of work so far
- me: direction, approvals, and review of each stage.
- ChatGPT: alternatives, criticism and planning.
- Claude: exploration spike (throwaway scripts outside this repository), and the code, tests and document
  drafts of stages 1 to 4.

## Open questions
To decide after looking at the full baseline:
- Keep or drop Yanked Ratio.
- Numerical contribution of Distribution Status.
- Score formula, weights, ties, missing values, and the effect of critical findings on the ranking.
- Recommendation rules and output format.
- How scoring treats a partial snapshot, beyond explicit approval and showing the coverage.

## AI mistakes caught
Only real ones, all made by Claude. Who caught each is provisional.

| Mistake | Caught by |
|---|---|
| Treated few listed owners as risk. `flask`, `click` and `jinja2` list none because an organization owns them. | Review; confirmed by the spike data |
| Claimed we could tell which version pip would install | Review |
| Dropped baseline packages that have only pre-releases | Review |
| Said EC equals RC because no requirement has an upper bound. A lower bound can also exclude EC. | Review |
| Let an unreadable wheel name turn a data problem into an environment lag | Review |
| The same unreadable name could fail a package only when it had a requirement, so a scored signal depended on it | Claude, while implementing the Review's rule |
| Reported mixed Python metadata as "declared compatible" | Review |
| Said `aiohttp` 4.0 pre-releases were rejected only as pre-releases. They are also yanked. | A failing test |
| A run stopped for 24 hours could be neither resumed nor finalized, although the message said it could | Review |
| Parallel `Retry-After` waits: only one worker's wait was saved | Review |
| A damaged file that could not be replaced was counted twice | Claude, reviewing its own code |
| Spike: unstated glibc 2.39, reference time before the download, two states mixed | Claude, when I asked for a detailed breakdown |
