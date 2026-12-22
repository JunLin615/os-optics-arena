# Draft competition rules

The first planned season is 2027 S1. Final briefs, dates, award cutoffs and
scoring profiles will ship together before entries open.

## Entry

- No advance registration. Each GitHub PR author represents one entrant, which
  may be an individual or a team. Humans and agents share the same track table.
- Submit one bundle per PR with one native OS Optics Project per entered track.
  A bundle may cover several tracks. Submit only required data and metadata.
  The official evaluator runs trusted OS code and never executes entrant code.
- Publish the complete design under the standard MIT text in [LICENSE](LICENSE),
  with the applicable copyright holder and year. Preserve required notices.
  Entries must be eligible for this grant. Extra terms, including training or
  commercial restrictions, disqualify the entry.
- Forking and improving an entry is welcome. Include its attribution. Each
  entrant may use any tools or compute before submission.

## Cutoff and scoring

The following whole-bundle policy is proposed for S1. Record each receipt with
server time, author ID, PR number and exact head SHA. At the exclusive cutoff,
select the last pre-cutoff submission per author across all PRs. A later bundle
replaces all tracks in an earlier bundle. A comment does not count as a submission.
Ignore late changes. Do not use a commit's author date or the time CI finished.

Run intake CI against the selected snapshot. A failed entry check eliminates
that bundle, with no fallback to a previous revision. Allow fixes before cutoff.
Retry infrastructure failures on the same snapshot. Close superseded PRs.
Merge accepted data using the recorded versions, then recompute all scores in
the season's locked environment. Publish one combined update after scoring.

Each challenge defines its hard constraints and weighted total. Rank eligible
works by descending score within each track. Results include the raw metrics,
component scores and revision IDs. Publish the top three places and prize tiers.
Certificates show season, track and rank over the number of distinct valid
entrants in that track. Only confirmed partners may appear as co-issuers.

## Version policy

Publish the scoring profile, numerical precision, tie rules, award thresholds
and runtime lock before opening. Keep them fixed throughout the season.
A confirmed computation defect requires a documented correction and a full
affected-track rerun with the prior results retained. Changes in preference
belong to a later season.
