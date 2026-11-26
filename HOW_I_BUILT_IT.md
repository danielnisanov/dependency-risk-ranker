# How I built it

## What I delegated to AI

Claude Code wrote most of the code, the tests, the data-collection runs, the research scripts and the first
drafts of the documents. It worked in small steps from plans I approved, stopped after each step for review,
and reported measurements rather than impressions. ChatGPT was my technical reviewer and design advisor: I went
through plans, code and results with it, compared alternatives and challenged decisions. When an idea or a
finding came from ChatGPT or Claude, it is theirs; choosing whether to adopt it, and the responsibility for that
choice, are mine. I approved every plan and every commit.

## What I kept for myself

I defined what risk means here and kept every model and product decision. The most important ones:

- **Preprocessing.** The tool does not recompute the baseline for every run. A frozen snapshot of the 5,000
  packages is processed once, and the signals and statistics are saved and checked before every reuse.
- **Determinism and freshness.** The same input must always give the same result, so every score is measured
  at the snapshot's reference time and never at today's date. To keep results from going stale, the snapshot is
  meant to be refreshed periodically.
- **Data before the model.** I did not want a formula before knowing what the data looks like. We analysed the
  baseline first: distributions, overlaps between signals, and where the 40 packages fall. That analysis decided
  the three scored signals and the normalization.
- **RMS.** I chose the root mean square of the three normalized signals, so one extreme signal is not cancelled
  by good results elsewhere. Equal weights, because other weights would need data on real failures.
- **Alternatives through the same model.** An alternative is scored against the same baseline as the original,
  and critical findings come before the score.
- **Recommendations that match the risk factors and reduce the user's work.** Each recommendation follows what
  drove the score, says what to do first, and leaves the user only the checks that need the application itself.

I also verified the work. Every change was compared with the previous scores, ranking, findings and data
checksums. The same run had to give identical files on Python 3.11 and 3.13, also from a clean copy without the
cache or the network. Bugs were injected on purpose to confirm that the tests catch them. The final version has
699 tests.

## Risk model and assumptions

Risk here means the relative operational exposure of relying on a package in one target environment, according
to its PyPI metadata. It is not a probability of failure or a measure of quality. I adopted Claude's proposed
target environment of CPython 3.12.0 on Linux x86_64 with glibc 2.28, since the assignment specifies only
Python 3.12 on Linux.

The model combines three signals — Environment Compatibility Lag, Project Release Age, and Distribution
Status — normalized using strict empirical percentiles against the baseline and aggregated using RMS. Critical
findings affect treatment priority independently of the numerical score. The model, its experiments and its
limits are in [RISK_MODEL.md](RISK_MODEL.md).

## An AI mistake I caught

In my review of the recommendation code with ChatGPT, we found that it treated the `fixed_in` field of a
vulnerability as a range: any release at or above a listed fix counted as fixed. The tool could therefore
recommend an upgrade to a version that no report lists as fixed, and present it as the solution to a known
vulnerability: confident, wrong advice on exactly the question where it matters most.

Claude confirmed the problem against the code before changing anything. The fix accepts only versions that every
report lists explicitly, compares them as versions, never calls the result safe, and falls back to Review when no
fix is listed, as for `pycrypto`. Regression tests cover these cases, and scores and rankings were checked to be
unchanged.
