# Changelog

## 0.5.5 - 2026-12-29

> The Planspiel Studio user interface is still under active development. Screens, controls and workflows may change between releases.

On macOS arm64, both Python 3.11.10 and 3.12.7 reproduced all 700 reference worlds and passed all eight scenario checks. The 165 historical compatibility cases passed on both versions. We used synthetic model services to generate the 55 verification recordings.

The full offline suite on the local candidate passed 7,319 tests on each Python version. Eleven parameter combinations were inapplicable. The Studio browser module was skipped because Playwright was unavailable.


The following SHA-256 digests identify the package contents and temporal evidence. To check the temporal records, run `python -m planspiel.temporal compare` and `python -m planspiel.temporal digest`.

| Component | SHA-256 |
|---|---|
| Simulation | `9b75fce3c2acf6fad1baf571cff88e75473a0b7c443b114c6489ec43d136898d` |
| Analysis | `3882533762fc4f7853bfacc3df22cc9a8cac4ea29958d6a8ee102ab165720386` |
| Application | `b079397bb05656bf2e434841e5339dfbef64e7b03b49a35518fc376aa472b436` |
| Source | `af1e6825ea1c0327ddd681c141b388b878d84685d26acf9681163c19f650004a` |
| Temporal records | `7bacf5682e3eff043b22522e74188893e980a4bcc3a952cc138cae85ab55d671` |

**The sampling kernel (sampling protocol 2).** The numbers a world draws change with this version: a world of
0.5.5 is not the world 0.5.4 made from the same seed. Records say which protocol drew them.

- **The uniform.** Every uniform is the middle of one of 2^52 equal bins of (0, 1), computed with integers and
  one exact division: never 0, never 1, the same on every build. Before, the hash was divided by 2^64.
- **Draw addresses.** A distribution with a key (`dist.*(…, key=…)`) draws at an address of its own family; a
  random call of a model expression at the address of its family and its static site in the expression; arrivals
  at addresses that carry the window and the clock offset. Two families on one key no longer share a number, a
  branch of an expression that is not evaluated no longer moves the other calls, and a random call with a
  missing operand draws nothing. `uniform=` passes a uniform obtained with `core.keyed` where sharing is meant.
- **Transforms.** One uniform per draw, through the public library functions: `scipy.stats.expon.ppf`,
  `scipy.stats.weibull_min` and, for the normal, `scipy.special.ndtri` (chosen by measurement on three
  platforms). A normal no longer uses Box-Muller on two uniforms; without a key its stream's counter still
  advances by two, so later draws keep their positions. New: `dist.weibull` and `weibull_cdf`, `weibull_sf`,
  `weibull_ppf`, also in model expressions.
- **Checked before a draw.** Parameters, and the family's values at the two ends of the uniform's range; a
  refusal draws nothing. Newly refused: a negative `sigma` for `core.gauss`, `core.keyed_gauss` and a lognormal
  (0.5.4 accepted it and mirrored the value); categorical weights that are not finite or sum below the smallest
  normal number; an arrival window, clock offset (an integer 0 to 1439) or rate that is not valid, and an
  arrival call that expects more than 500,000 candidates; a seed that is not an integer; a random call in a
  measure's `opportunity`.
- **The specification sentence.** A model's specification states the draw address in its `key_scheme` field. It now
  names the key `[subject, mechanism, opportunity]` with the draw's family and static site, and every
  opportunity the compiler forms (a test reads them from the compiler), among them `at` of an event's drawn time and
  `['do', minute]` of an intervention on a delayed effect; before, it named a slot the address does not have. Every model's digest
  changes with it, and a specification written with the earlier sentence is refused by `Model.from_spec`.
- **Outcome domain (external audit of 0.5.4, S5).** An outcome is held to its declared kind before any statistic is
  computed: a flag is 0, 1 or missing. Any other value is an analysis error (`scenarios.OutcomeDomainError`) naming
  the metric, the subject and the value - for every estimand and every reader of outcomes (comparisons, axis
  comparisons, the outcome table, intervention effects). In 0.5.4 only the patient-weighted comparison of a flag
  checked this; a seed-weighted comparison accepted 2 and 3 and classified the result. The scenario checks have a
  new check, `outcomes`, that refuses a flag returning anything else.
- **Intervention effects with their denominators (external audit of 0.5.4, S8).** Per effect (recipients, peers,
  system) the summary now states `subjects` (matched in the original and the branch), `observed_pairs` (both
  outcomes observed), `changed` among those, `missing` pairs by side, `only_original` and `only_branch` (subjects
  on one side only) and `mean_n`, the number of pairs behind `mean_difference`. In 0.5.4 a pair with a missing
  outcome counted as changed while the mean used the numeric pairs only, and its denominator was not exported.
  The report and Studio show the same counts; a summary saved by an earlier version is shown as recorded and
  says so. An original row without recorded roles is no longer read as if every decider had the compared role:
  the intervention is withheld with that reason.
- **No patient-level interval in the outcome table (external audit of 0.5.4, S6).** A flag row of `outcomes` no longer
  carries `wilson95`, a Wilson interval over the subjects of all seeds as if they were independent. The counts and
  the seed-level interval (`ci95_seeds`) stay. A summary saved by an earlier version keeps the field it was
  written with; the report and Studio never printed it.
- **Checks report counts, not an interval (external audit of 0.5.4, S7).** A check of an experiment no longer carries
  `wilson95`: its cases are replays, branches and reruns of the same worlds, not independent observations. It
  states its cases (`n`), how many `passed`, its `failures`, and the independent `seeds` and world `configurations`
  its cases cover (`null` where a case names no world). The report and Studio show these columns. A summary saved
  by an earlier version shows its interval as recorded, with a sentence saying what it is.
- **Temporal integrity on both prefixes (external audit of 0.5.4, R1).** `checks.temporal_integrity` cuts the
  unperturbed and the perturbed course at the same minute and compares the two prefixes: their number of decision
  moments first, then per moment the minute, the deciders, the observations and the actions. In 0.5.4 it walked the
  unperturbed prefix only, so a decision that the perturbation inserted before the cut went unseen - most clearly
  when the unperturbed prefix was empty. A course ended by the step budget is "not tested" for its cuts (listed in
  `not_tested`), never "passed". Every packaged scenario has the status it had. The check relies on honest `at`
  declarations and does not establish non-anticipation for arbitrary procedural code.
- **Domains of count, time and grade.** With the flag, every compared kind has a domain that is checked where an
  outcome is read: a count is a whole number, not negative (zero is an observed value); a time is a finite number,
  not negative, or `None` when the event was not reached - an observed non-occurrence, not an error; a grade is a
  finite number, within the `min` and `max` its metric declares, where it declares them. A bool is a flag only.
  The scenario interface check refuses a declared range that is not numbers in order or not on a grade.
  **A count, a time or a grade that is not finite (NaN, +inf, -inf) is an analysis error in every reader:**
  comparisons, the outcome table, the intervention effects, the reach flag and the scenario's own outcome check
  refuse it with `OutcomeDomainError`, naming the metric, the subject and the value. It is never read as missing,
  as zero or as "not reached"; `None` stays missing (for a time: not reached) and zero stays an observed value.
  An earlier development state of 0.5.5 showed the mean and the extrema of such a row as "unavailable"; no table
  is written now. A summary saved with such a value is shown as recorded, with a line that says it is not a valid
  analysis of this version. Finite values whose sum or difference leaves binary64 are still valid, and what
  cannot be computed from them is still "unavailable" with its reason.
- **A flag is a rate in the outcome table in every spelling.** In 0.5.4 a flag given as 0 / 1 numbers was summarised
  as a mean with a minimum and a maximum; it is now a rate with its count and seed interval, as a bool flag is.
- **The numerical environment is recorded and decides what may be confirmatory (external audit, the reply on the
  two open points).** NumPy and SciPy compute the keyed draws and the intervals; no identity recorded their
  versions. `identity.DEPENDENCIES` now includes both, so every record written from now on names them, and a
  summary has `analysis_environment` beside the environments of its worlds. A comparison is confirmatory only
  when both are combinations that were tested together (`planspiel/tested_environments.json`; reasons
  `environment_untested`, `environment_unknown`); a combination on the table's `incompatible` list raises
  `stats.EnvironmentIncompatible` before anything is computed (the list is empty).
  - **On a build that is not listed, results are exploratory at most.** Listed in 0.5.5: CPython 3.11 with NumPy
    2.4.6 and SciPy 1.17.1, and CPython 3.12 with NumPy 2.5.5 and SciPy 1.18.1, each on macOS arm64, Linux
    aarch64 and Linux x86-64. The interpreter is matched on major.minor.
  - **The two Linux x86-64 rows rest on a native run of 28 December 2026,** one per tuple, not on the emulated
    runs of 26 December. Measured there: the 700 reference worlds end as recorded, and the numbers of the fixed
    analysis equal the saved numbers byte for byte. Not measured there: the full test suite and the validation
    studies. The whole analysis payload with its states cannot agree on a build before it is listed, so it was
    checked after the rows existed: on 28 December 2026, at the commit that holds the rows (`52209e9`), a second
    native run gave the whole saved payload byte for byte, with both primary comparisons confirmatory, on CPython
    3.11.18 with NumPy 2.4.6 and SciPy 1.17.1 (Intel Xeon Platinum 8370C) and on CPython 3.12.16 with NumPy 2.5.5
    and SciPy 1.18.1 (AMD EPYC 7763). The first run, at `c56d63b`, was on an AMD EPYC 7763 and an Intel Xeon
    6973P-C. This result is recorded in `docs/validation/README.md`, not in the table: the two rows still say
    `reference_worlds` only. The full test suite and the validation studies did not run on Linux x86-64.
    Both commits are development commits that are not in the public repository
    (`docs/validation/reproduce.md`, "Development commits").
  - **Every record written before this version is "unknown":** it names neither library.
  - The table is about numerical agreement between builds, not about whether an interval method is valid. A tuple
    leaves out the C library, the processor's features and the build of the SciPy wheel.
  - `analysis.payload(summary)` and `analysis.comparison_payload(c)` give a result without its provenance, for
    comparing the numbers of two analyses; provenance is removed where it stands, by path.
  - A world is classified by the producer of **every** one of its decision records, not the last: one step from
    an untested or unrecorded build decides. The summary's `environments` is read the same way, with
    `environments_unrecorded`.
  - Each row of the table says what was measured on that build and when, in fixed words; no row claims a suite
    or an analysis that did not run there. `python -m planspiel.conditions --environments` prints the table and
    this build's status and exits 1 when a platform meant to be supported has no row (`supported_platforms`:
    macOS arm64, Linux aarch64, Linux x86-64). The test suite prints the real build's
    status in its header.
  - A saved comparison that recorded a value that is not finite is shown as recorded, with a line that says it is
    not a valid analysis of this version.
  - `tests/reference/build_check.py` runs the 700 reference worlds and the analysis of a fixed regression set on a
    build; `tests/data/analysis_payload/` holds the payload the four listed builds gave, byte for byte, and
    `tests/test_analysis_payload.py` compares it. On 26 December 2026 the numbers were also identical on two
    x86-64 builds run under emulation; no row rests on that run.
  - The test suite classifies the test process's own environment as a listed one through one fixture
    (`tests/conftest.py`), so its states do not depend on the machine; `tests/test_numerical_environment.py` uses
    the real environment.
- **Temporal integrity is a check of every experiment, read from a record (external audit of 0.5.4, R1 and S1).**
  An experiment does not run the temporal-integrity procedure; until now nothing connected its result to an
  analysis. The check `temporal_integrity` reads a record of the procedure for the scenario and each world
  configuration (`python -m planspiel.temporal make`, `--temporal-record`; packaged records for the packaged
  scenarios). A record is bound to the simulation digest, the sampling protocol, the procedure's rule and
  implementation, the scenario, each complete world configuration and the seeds, cuts, budget and policies. A
  stale, absent, unreadable, malformed or mismatched record, or one that did not test every cut, is "not
  executed", never "passed": the run stands and **no comparison of that configuration is confirmatory**. "Not
  applicable" needs a run that shows nothing drawn after any cut and no undeclared draw. A record establishes
  that the stated configurations passed this procedure, not temporal integrity for every execution.
  - The packaged records are data only, in `planspiel/evidence/temporal/`, a directory **no digest of the
    package covers** (`identity.EVIDENCE_DIR`); they have their own digest (`identity.evidence_digest`). The
    simulation, source, analysis and application digests are computed without them. A release makes them again
    and compares them (`python -m planspiel.temporal compare`).
  - **Every simulation-class change makes every record stale.** The packaged records of this version are made
    again as the last step before the fixtures are recorded.
  - Not established by the packaged records: `triage_desk` with every subject arriving at minute 0 (the worlds of
    `experiments/ci-triage.yaml`). A user's scenario or model has no record until one is made.
  - `experiment.evaluate` takes `temporal_records=`; `python -m planspiel.experiment` takes `--temporal-record`.
  - Among several records that match, the most cautious status decides (failed, then "not tested", then passed):
    a supplied record cannot overrule a packaged one that failed. The check and the report say how large the
    recorded procedure was (seeds, cut shares, decision budget) for the configurations that have a record.
  - Wherever the checks are shown as one word - the last line of `python -m planspiel.experiment`, Studio's run
    list and overview - a run whose temporal-integrity check was not executed reads "passed; temporal integrity
    not executed", never "passed" alone (`experiment.checks_word`).
  - The dataset export and the calibration summary read outcomes through the domain rule too: a value outside its
    kind, a value that is not finite included, is refused (`ExportError`, `OutcomeDomainError`) and never exported.
- **One state per comparison: confirmatory, exploratory or descriptive (external audit of 0.5.4, S1, S4, B3 and
  the reply on time outcomes).** Whether a comparison showed an interval and a direction was decided in several
  places, and an interval that was withheld stayed in the result (`interval_computed`). Now every comparison
  carries `state`: the state, the reasons it is not confirmatory (codes with counts), what may be shown, the
  verdict of the checks in scope and the rule's version. It is decided once, where the numbers are computed,
  with the experiment's checks passed in; nothing changes it afterwards. Visible changes:
  - **`interval_computed` is removed.** An interval that is not shown is in no field of a result
    (`interval_available` says whether one could be computed). `ci`, `favours` and `sensitivity_ci` are written
    from the state.
  - **A direction ("favours") needs the confirmatory state:** a primary contrast fixed before the run, within
    the tested conditions, every check in scope passed or not applicable, nothing missing. A failed check for a
    world the comparison reads, or a check that applied and did not run, withholds every interval; a check that
    failed only for worlds the comparison does not read leaves it untouched.
  - **Anything missing forbids every interval,** also one asked for: an outcome missing among matched
    subjects, a world not complete under both sides, a subject under one side only. For a patient-weighted flag
    whose worst-case and best-case bounds exclude zero the report adds a sensitivity sentence about this sample.
  - **A metric that is not the primary shows an interval only on request,** marked exploratory, and never a
    direction - also within the tested conditions, where 0.5.4 showed both.
  - **Direct calls:** `stats.compare`, `compare_axis` and `paired` take `checks=` (and `paired` `primary=`).
    Without them they return no confirmatory comparison and no direction (reason `no_checks`).
  - **Time outcomes:** a time of `None` is "not reached", an observed non-occurrence; a status the scenario did
    not produce is missing. A comparison of times is always descriptive, with the paired `occurrence` table.
    `primary: reached:<time metric>` names whether the event is reached as the confirmatory question; it is
    never put in a time primary's place. A time as the primary gets a notice when the file is loaded.
  - A comparison by world axis with several strata and no stated scope, and a family across strata with a
    declared stratum that has no complete world, are never confirmatory.
  - The report and Studio print each comparison's state and reasons, from one shared reading. A summary saved
    before states existed is shown as recorded, with a line that says so.
  - `experiment.evaluate` takes `requested=`: whether a check of branches applies is decided from what the
    experiment asked for, not from the pairs that exist.
  - The percentile range beside an interval shown on request is marked exploratory too. A reach endpoint is
    described as an increase or a decrease of the event's occurrence, never as better or worse. The validation
    pages say that coverage conditional on the reporting rule permitting inference was not estimated.
  - A confirmatory comparison without a direction says why in its state line (few seeds, the same contrast in
    every seed, an undeclared extreme event rate, equal interval ends, an interval that includes zero).
  - "Outside the tested conditions" stands once beside a comparison, in the state line with the condition
    after it; the report and Studio take the note from one function (`stats.tested_note`). Before, both
    printed the phrase twice.
  - The sentence on the missingness mechanisms outside the tested conditions is written for outcomes missing
    among matched subjects too; 0.5.4 wrote it only when a world was lost.
  - **An intervention effect says what the checks found for its branches** (`checks`: status, the failed and
    unexecuted checks, the number of its branches a failed check names; `analysis.effect_checks`). An effect
    derived from a branch that failed a check is kept and marked in the report and in Studio; 0.5.4 showed it
    unmarked.
  - Studio shows an experiment's notices (a time as the primary) on the snapshot page, under the preview and
    the run, and at the approval; they are part of the plan the approval binds.
- **Every check is listed, with an id, a scope and one of four statuses (external audit of 0.5.4, S1 and B3,
  first part).** `checks.json` and the report listed a check only when it applied, so a check that did not apply
  could not be told from one that was forgotten. Every check is now listed with a stable `id`, its `scope` (the
  world or the branch of a failed case; for E6 the whole experiment when a failed run belongs to no recorded
  row), `affected` (every failed case by name, not capped at 50 as the failure texts are), `unidentified`, and a
  status: passed, failed, not executed, or the new **not applicable** with its reason. Not applicable fails
  nothing; not executed still fails the experiment. An experiment without branches therefore shows seven more
  lines in its table of checks, each "not applicable". `experiment.CHECKS`, `STATUSES`, `not_applicable` and
  `checks_failed` are new. This step records scope; no comparison is withheld by it yet.
- **Four coupling statements in place of one (external audit of 0.5.4, S9).** A summary's `coupling` was one
  sentence, and a passed scenario oracle made it "established: ... the same seed is the same population under
  every condition". The oracle is checked world by world and compares no two worlds. `coupling` is now a mapping
  of four statements, each with a status and a sentence: within-world correctness (the oracle), subject
  identifier correspondence (from the comparisons' pairing; identifiers, never "the same subjects"),
  baseline-state correspondence (**not verified** in every report: no check compares baselines across
  conditions) and stochastic disturbance correspondence (by construction where every draw of the compared worlds
  is keyed; not established where a stream is drawn in sequence, with the streams named).
  `analysis.coupling_statements` and `coupling_lines` replace `coupling_statement`. A summary saved with the one
  sentence is shown as recorded.
  **The dataset description (manifest.json) is format 3:** its `coupling` has no aggregate `status` any more
  (format 2 said "established" when the oracle passed on every exported world); the four `statements` are what it
  says, with `within_world_reason` when within-world correctness is not verified. `dataset.read_coupling` reads
  formats 2 and 3 - a format-2 "established" as within-world correctness only, never as correspondence between
  worlds - and refuses any other format by name (`dataset.UnsupportedDescription`). A description written by
  0.5.4 stays readable; a reader that looks for `coupling.status` must change.
- **The scope of a family by world axis is stated, not assumed (external audit of 0.5.4, S3).** A comparison by
  world axis is made once per combination of the other world axes. An experiment with several such strata now
  states `analysis.family_scope`: `per_stratum` (each stratum a separately prespecified question, level alpha /
  contrasts in the stratum - the level 0.5.4 used silently) or `across_strata` (one question over all strata,
  level alpha / all contrasts). **An experiment file that compares a world axis over several strata and does not
  state it is refused**; with one stratum, or for a comparison of agents, the field is refused. A file without
  the field keeps its analysis digest. For an axis, `primary_contrasts` names values of the axis (it was not
  checked, and a named value matched nothing), and `multiplicity: none` needs one primary contrast, as for
  agents. The report names the scope, the strata and the contrasts, and says that a difference between strata
  is not shown by comparing their results.
- **The tested conditions, corrected and regenerated (external audit of 0.5.4, S2 and S10).** The family evidence of
  ADEMP 2 module D is labelled by what the study generated and evaluated: continuous outcomes, the percentile
  interval with Bonferroni levels, a family of three, alpha 0.05, 2,000 resamples. In 0.5.4 it was labelled binary,
  and any family was looked up against it. A family is now within the tested conditions only when its outcome
  kind, its interval method, its size, its level and its resamples match the evidence; **no primary family is
  within tested conditions in 0.5.5**, so a family's comparisons report the estimate, and an interval only on
  request, marked exploratory. `tested_conditions.json` and `docs/validation/conditions.md` are regenerated from
  the six studies run again with this version: 196 of 200 groups are unchanged and the four family groups carry
  the corrected label with the same verdicts. The general note "no comparison was found adequate below 30 seeds"
  is gone: what the tests say about a number of seeds is stated per comparison, from the table
  (`stats.condition_sentences`). `docs/validation/validation-functions.md` records, with a test, that the
  functions the studies call are unchanged since they ran.
- **The compiler version.** A model's specification states `compiler: 0.5.5` (0.5.4: `0.4.0`), because a compiled
  model draws at other addresses than before. A specification that states another compiler is refused by
  `Model.from_spec` with both versions in the message; every model's digest changes with it.
- **Stream names.** Seven streams of the three renamed scenarios carry the neutral names (`test_1`, `grade_1`,
  `function_grade`, `event_e`, `symptom_report`, and the intake streams by `drug_a` to `drug_d`).
- **Two protocols.** This version writes `sampling_protocol: 2` and reads 1 and 2. A record of protocol 1 - a
  release up to 0.5.4, or a 0.5.5 development build before the switch - keeps its integrity checks; it is not
  replayed, continued, branched, paired or exported together with records of this version. A release's record
  replays under that release in its own environment.
- **Interim producers.** A producer that writes the field with an earlier protocol than this code - a 0.5.5
  development commit before the switch, protocol 1 with the field - is named `interim` by the verifier. Its
  records can be checked for integrity and are replayed by no released package
  (`docs/random-streams.md`). A known protocol later than this code's is unreadable, never interim.
- **Across builds.** A library's last digits differ between platforms. The 700 reference worlds end at the same
  hashes on macOS arm64, Linux arm64 and Linux x86-64 (the last under emulation on 26 December 2026 and natively
  on 28 December 2026), because the packaged
  scenarios round before a drawn value reaches a state or a decision. A scenario that stores an unrounded draw
  has no such assurance.
- Not changed: the split fraction of a dataset (`planspiel.dataset`), which is not a simulation draw.

**Three packaged scenarios have neutral names.**

- The modules are `illness_x` (Illness X, the default scenario), `illness_y` (Illness Y, the tutorial's
  example) and `long_term_monitoring` (the engine test over months); Illness X's policies are in
  `illness_x_policies`. With them
  their state and record fields, stored texts, actions, policy ids, metrics, settings, observations and prompts
  are renamed: Factor A and Factor B, Test 1, Scan 2, treatment A, procedure B, Grade 1 and Grade 2; level 1,
  level 2, a symptom score, drugs A to D and event E. Vital signs keep their names (temperature, heart rate,
  blood pressure). `triage_desk` and the other scenarios are unchanged.
- **The earlier module names are gone.** They are no modules and do not load: an import, an experiment file
  or a command line that names one of the three scenarios by its name up to 0.5.4 fails and has to use the
  new name - `planspiel.scenarios.load("illness_x")`, `scenario: illness_y`. There are no stub modules and no
  aliases.
- The scanner setting is `scan_2_units` (`--scan-2-units` on the command line). Its name up to 0.5.4 is not
  accepted any more: it is refused like any setting or option the scenario does not have.
- **Not accepted any more:** the earlier policy ids, action names, metric names and field names. An experiment
  file that names them is refused with the names the scenario has. The run command's default policy is
  `scan_now`.
- The rename changes names only. For each of the 540 reference worlds of the three scenarios the course is the
  same at every step under the new names; this was compared before the reference hashes were regenerated.
  The names are part of a state, so these worlds' state hashes and this version's simulation digest differ
  from earlier versions. `tests/data/reference_hashes.json` is regenerated under the new names: the 540
  worlds of the three scenarios have new keys and hashes, the 160 others are unchanged.
- Scenario names in the entries of earlier versions below, and in the records under `docs/validation`, were
  changed to the names of 0.5.5.
- Seven random streams were renamed with the sampling switch (above; `docs/random-streams.md`).
- The controls that need a record of an earlier producer, or an original Gleitzeit archive, are not in the public
  test suite. The maintainers run a separate regression suite on original recordings from earlier producers and on
  historical Gleitzeit archives, against the same candidate. It holds the verifier's checks on such runs as a
  whole: step-record producers, the protocol contradiction, a producer this host cannot replay, recorded policy
  evidence, the unsealed failed run, and the archives' decision forms. The public suite keeps the checks whose
  inputs the tests build themselves - identities of the release table, constructed producers, reports and rows -
  and the checks on the recorded runs under `tests/data/s7`.

**Gleitzeit 0.6.0 is the dependency.**

- The floor is `gleitzeit>=0.6.0`, the version this release is tested with (it was `gleitzeit>=0.5.8`). An
  environment with an earlier Gleitzeit has to upgrade it.
- Studio finds the access token through Gleitzeit's public `gleitzeit.client.find_token`, new in 0.6.0, where it
  imported an internal module. The token, the statement of where it came from and the refusal to start without one
  are the same. No module of the package imports a Gleitzeit module outside `gleitzeit`, `gleitzeit.client`,
  `gleitzeit.limits` and `gleitzeit.decisions`.
- `ci/live-from-wheel.sh` installs Gleitzeit 0.6.0.
- With the floor at 0.6.0, texts that described Gleitzeit 0.5.8 are corrected. Visible changes: the note under
  a plan's counts (Studio's approval page and `execution_bound`'s `intended_execution`) says that a submission
  is sent at most once and that one whose answer is lost has an unknown outcome, where it said a workflow could
  run twice; the "outcome unknown" message of a failed submission no longer says "possibly more than once".
  Gleitzeit's `OutcomeUnknownError` is recognised by its public class, not by its name. No count and no rule
  about sending again changed: Planspiel never sends a submission again.

**The installed check reads the installed package** (`ci/installed-check.sh`).

- Its export of the release's tag now holds `pyproject.toml` and still no `src/`. Five tests read the release's
  metadata; without the file all five failed. An export with a `src/` is refused.
- The export also holds the script itself, when the tag has it (from v0.5.1 on). `pinned 0.5.0` still exports
  v0.5.0, which has no `ci/`. A tag whose tests read the script but which lacks it is refused rather than exported
  without it.
- The script sets `PLANSPIEL_INSTALLED_CHECK=1`. The tests that read the package's files then read the installed
  distribution, by its own file list, and only if it is the planspiel the tests imported. These are the scans for
  Gleitzeit imports, for the version wording and for Studio imports, and the validation-function hashes.
  Documentation is read from the export. Before, they looked for `src/planspiel` in the export, which has none.
  Five failed: the four validation-function tests, and the positive scan for Gleitzeit imports over an empty walk.
  Four passed over no file at all.
- Every such scan must see the package's own modules, so a scan over nothing fails. In a checkout the tests read
  `src/planspiel` as before, and a checkout without it fails rather than passing.
- The analysis payload's own interpreter (`tests/reference/build_check.py`) confirms where it imported planspiel
  from before it computes anything. In a checkout that is the export's `src/planspiel`. In an installed check it is
  the installed distribution: it puts no `src/` on its path and refuses one in the export. `--origin` reports the
  origin alone.
- No change to the package.

**The verifier reads a producer before it reads history into a record.**

- Record forms: an earlier decision form is judged by the run's producer as the typed reader reads it. Under a
  producer that cannot be read it is a problem and is no longer labelled historical playback; a structured
  decision attributed to a verified 0.5.3 or 0.5.4 release is reported as a contradiction (those releases made
  none); a contract is an exact integer. Only a release's own 0.5.4 decision form is historical playback.
- A record that names known simulation code - this installation's, or a verified release's - with another
  sampling protocol is refused for analysis, export and new work. Nothing else about producers changes; this
  version reads and writes protocol 1.
- A run without a recorded decision policy: the reason no longer says which policy it was made under. A first
  step that records `family` without a policy is inconsistent; where the policy could not be checked, the run
  says so.
- The verifier reports a run whose readable producer names known simulation code with another sampling protocol
  as failed, with the contradiction under its producer check. Before, such a run was classed "unavailable on
  this host" and the contradiction stood only in its playback text. No record this version can read is
  affected: it reads and writes protocol 1.
- The verifier reads the producer of every step record of a run, not only of its first step. A step record
  whose producer is unreadable, or is another producer than the first step's, fails the run with a problem
  under its producer check that names the step record. Before, such a run was classed "unavailable on this
  host" when this host could not replay it and no collected copy was supplied. A step result that names no
  producer at all, or whose decision record is not a mapping, fails the run the same way. The runs of the
  test records are judged as before.
- When this installation's own identity cannot be read, the verifier lists that as unavailable for the run. It
  no longer reports it as a problem of the record's producer.

**Recorded rows are admitted on every call that takes them.**

- The comparison and table functions (`planspiel.stats.compare`, `compare_axis`, `paired`, `pairs`, `bounds`,
  `denominators`, `operating_conditions`; `planspiel.analysis.outcomes`, `outcomes_with_settings`,
  `intervention_effects`) now check their input the way `analyse` did for its rows: every complete row comes
  from one readable producer, or the call is refused with an error that names the row. Before, a direct call
  returned a comparison also for rows of mixed, missing or unreadable producers.
- A complete row names its `id`, `method`, `agent`, `config` and `ok` and carries its steps with their decision
  records and its final state. A world that took no step needs its recorded start producer, passed as the
  keyword `starts` (`{row id: producer}`). The lines of `runs.jsonl` are summaries and are refused; the API
  reference no longer suggests passing them.
- The members of an intervention pair (original, branch, full rerun) are checked together: one producer, and no
  contradiction in method, configuration, `parent`, `after_decision` or `compares_to`. In `analyse` a pair must
  belong to one of the rows - the same record, not only the same id - and a supplied row of a branch or rerun may
  not state another original, decision or branch than the pair's.
- Valid input gives the same results as before. Functions that take numbers or clusters are unchanged. No saved
  file or format changes.

**No Wilson interval.** `planspiel.analysis.wilson` and the field `wilson95` are removed (see the two entries on the
external audit above): the package computes no interval that treats subjects or the cases of a check as
independent observations. Summaries written earlier keep and show the values they recorded.

**Two small examples** (S11b, `docs/examples.md`).

- `two_job_queue`: two jobs, one server; when both wait at once a dispatcher chooses which is served first. Cost: each
  job's weight times its completion minute, summed (defaults: 150 serving j1 first, 70 serving j2 first). Policies
  `first_come`, `shortest_first`, `weighted_shortest_first`.
- `information_acquisition`: a subject may carry Factor A, hidden; the decider buys Test 1 (cost 1, its result 30
  minutes later reveals Factor A), treats (3) or releases (10 if Factor A is present). A second Test 1 is refused and
  not charged. Policies `treat_all`, `release_all`, `test_then_act`.
- Both are illustrative, with display labels (`DISPLAY`), scripted example files, offline reproductions that
  the tests run, and the scenario checks. The 700 reference worlds are unchanged.

**Neutral labels and the command line's summary**.

- The package summary: "Reproducible discrete-event simulation and counterfactual experiments with scripted and
  AI agents."
- What a reader is shown names the packaged scenarios by neutral labels: Illness X (`illness_x`), Illness Y
  (`illness_y`), priority queue (`triage_desk`), long-term monitoring (`long_term_monitoring`). This covers the
  README, the documentation, Studio's scenario descriptions and experiment pages, newly rendered reports (the
  Scenario line, both modes) and the command lines' help. The label a reader sees is a module's `DISPLAY`, which
  is not part of the state; it is looked up for the full packaged module name
  (`planspiel.scenarios.display_label`), and a module of your own keeps its recorded name and is never imported
  for it. Three scenarios then also got these names for their modules and for everything a world is made of
  (the entry above); their states therefore hold the neutral words too. Saved reports are not rewritten
  (docs/scenarios.md, Display labels). The generic report explanations speak of subjects.
- `python -m planspiel.workflow`'s closing summary no longer fails after a successful world whose actions have no
  `action` field (it raised and exited 1): each actor's applied value is shown - an ordinary action token alone or
  with numeric hours in the compact form (`p1:wait(2h)`), anything else whole as JSON; for a rejected answer the
  value the scenario applied (its default, such as `wait(1h)`, or `null` where it applies none), the rejection itself
  under `invalid_actions` - and `outcomes` are the scenario's own subjects (a scenario with jobs reports its jobs). The line is a summary to
  read, not an encoding. A world that does not end, or a failed run, still exits non-zero.

**An example of interacting decisions with a common objective** (S9b, scenario `shared_bay`).

- Two dispatchers, one shared bay, one objective for both: urgency-weighted minutes in the system within the
  eight-hour window (urgent 4, routine 1), lower is better - each job from arrival to the end of its service or to
  the horizon (minute 480), whichever is first; a job unfinished at the end (waiting or in service) counts through
  the horizon and stays unserved, one arriving at or after it counts zero. Completion and the actual wait are
  reported apart; no completion time is ever assumed. The summary averages the per-job terms (the total over a
  world's jobs divided by their number): policies on the same worlds rank alike, but worlds of different sizes are
  compared per job, not per world.
- Whenever the bay is free and jobs wait (an arrival, the bay freeing, or 10 minutes after a job was left waiting -
  so an arrival can prompt a fresh decision before the ten-minute check; nobody at the horizon itself), each
  dispatcher with a waiting job dispatches or holds its oldest one; a held job waits. The bay takes the
  longest-waiting dispatched job, a tie by a draw keyed on the job, never on a role. Each sees its own job, the
  other's (urgency and wait), the bay and the objective with its cutoff - never the other's answer at that moment.
  An unreadable answer is a hold (recorded).
- Holding can help the common objective (an older routine job held back for a younger urgent one) and can hurt it
  (holding while nobody else needs the bay); both shown by forcing legal actions through the real advance from the
  same state. Examples: `experiments/shared-bay.yaml` (two model dispatchers, an Ollama model and an
  OpenAI-compatible alias configured in Gleitzeit) and `experiments/shared-bay-scripted.yaml`. Illustrative
  parameters only.

**A bounded scripted parent and model children** (S9, `continuations`).

- An experiment family of its own: `continuations: {prefix: {agent, decisions}, children: [{agent or cast, options,
  count}]}` - refused by name with `agents`, `branching`, `interventions`, `preview`, experiment-wide `options` or
  `analysis`; the parent scripted in every role, k within its one run's capacity in every world (never shortened or
  split); every child's assignment admitted and its own settings reaching its models; strict whole numbers.
- Per world: one parent run of exactly k transitions, read back by its own run id and proved at k (seals, chain and
  row, producer and sampling protocol, the planned start) before any child; every child bound to its plan and parent
  and its capacity planned before any is sent; children afresh from the checkpoint by `encounter_from`, continued
  under their own settings, each repetition its own world; nothing invented when the parent's world ends at or
  before k.
- Exactly what was asked: one value per setting throughout the family in YAML (path and both values named, typed),
  near spellings of `continuations` refused by name (any whitespace, zero-width spaces and byte-order marks around
  it, in any mapping the plan is given as - `reader` and `constraints` alike), every child's restored first run checked whatever `max_runs`,
  at most 10,000 child occurrences per experiment (a local limit on children, counted after the world configurations
  are formed and before any child is expanded), and the
  parent's recorded completion flags checked against its states before any child.
- Each run of a family records its occurrence (prefix parent and k, or child, k, index, repetition and parent run) as
  an input of its first step, on every segment, bound to the run it is built on (a prefix parent scripted in every
  role with its whole-number limit; a child's first branch at its own parent and cut, later segments after it),
  never in a provider payload; before any child is sent the outgoing
  dispatch is checked against the children declared in the plan, independently of the job builder.
- The verifier's expected inventory places parents (`prefix_parent`) and child occurrences (`continuation_child`);
  each child's model requests are checked against its own settings; ledger jobs are compared as recorded values on
  every submission, with one child lookup per pass; each run's recorded occurrence against its place in the plan and
  the submission record. Scope: the family's ancestry is established at the experiment level (plan, submission
  record, recorded occurrences); a single run verified alone shows only its own records; internal consistency, not
  an independent seal check. `execution_bound`, the summary and Studio's
  approval count parent and child work apart.

**The experiment's decision policy**.

- `reader` (`strict-v1` by default, `compat-v0`) and `constraints` (`require` by default, `omit`) are experiment
  fields, chosen explicitly and nowhere else: refused inside `options`, in any other form, written twice with two
  values, and as a look-alike key (`readers`, `constrains`). Studio's check, snapshot and plans carry the resolved
  values; the runner submits them with every run.
- Both workflows take the policy as an input, check it before the graph is built, give it to every model decision
  (`gz.model_decision`'s `reader` and `constraints`) and record it as an input of each run's first step.
- The verifier binds the plan's policy to every run's recorded policy and, by structure, to each model role's named
  request, reading and decision steps (definition, committed expansions, stored objects, task records and results);
  a run of this code without its recorded policy fails; an earlier record matches only the default it was made with.
- The start step's stored copies are bound: the run's definition, the definition its first commit submitted and the
  start's own node must agree, the decision policy included, and every stored graph object must be filed under its
  content address with the first commit's references resolving (`graph copies`). Every record at hand - this code's,
  the earlier producer's, the recovered copies and Gleitzeit's contract-1 archives - meets this; a manifest without
  a graph fails. (The earlier producer's records and the archives are checked in the maintainers' separate suite, see
  above.)

**Offline verification, failure accounting and recovery**.

- `planspiel.verify` and `python -m planspiel.verify`: one offline verifier of an experiment's runs against an
  expected inventory - no model, metadata or other request, no run started, inputs unchanged. Acquisition is apart:
  Gleitzeit serves no run manifest through its API, so whoever has access to its store or archive supplies the
  manifests; a run not supplied is unavailable, never verified.
- The expected inventory comes from the experiment's plan and the runner's submission record, never from the records
  under test. Each submission now notes its place before it is sent - world, method, the pair's job (k, alternative,
  spec), entry, parent, k, checkpoint, cast and submitted K - additional fields in the submission record. The
  inventory is bound to the plan (its digest, each original's planned K, the moment cap, the pairs it asks for,
  placed on the verified originals) and accounts for every receipt that carries a run id. A plan with pairs is not
  accepted without its verified originals; a no-agent plan is inventoried as the runner runs it.
- Per run: Gleitzeit's public `decisions.check` - its run-level verdict as well (a task recorded twice fails the run
  whatever its decisions say); each decision's record form fixed by the producer (a contract-1 decision is historical
  playback, never fresh inference; under a current producer it fails); each reused decision followed to its exact
  source task, recursively, with one source decision, equal content and no cycle ("verified through source",
  "source unavailable" or failed - never verified directly); the task list against the run's recorded definition
  (a surplus producer inside a recorded moment, a model decision relabelled scripted); every due item's agent
  against the submitted cast; scripted decisions and their collectors recomputed; K from the run's own definition
  against the submitted K (unusable or different: a prefix cannot be proved complete); the results and task ids a
  client collected, supplied apart, against the manifest; the plan bound to the run's recorded inputs - an
  initial run's seed, world and scenario, a restored run's scenario, every model request's selector and settings -
  so a trajectory filed under another planned world, or a plan with other settings, is found; the plan's run limit;
  the status the runner noted against the run's final status (an interruption, an in-place recovery, or a
  contradiction).
- Per world: the one trajectory check from its start (a branch from its original's verified state after k), an
  intended prefix (a preview, a world stopped at max_runs) named as one. The producer is verified apart from the
  verifying host: a different Python, platform or commit is reported; a different simulation makes the world's
  playback unavailable on this host - stated, never verified and never a mismatch.
- A failed run is accounted for from its records: the last verified state (the initial state when no step was
  committed), every decision by its logical identity (attempted, completed, applied, unapplied - orphans, with
  Gleitzeit's verdict), transport attempts apart with their delivery (delivered; not delivered, a refusal before
  sending kept apart; unknown - a timeout, a dropped connection, an unclassified attempt). A recovery is classified
  from records: after Gleitzeit's in-place retry a decision is retained or fresh and the earlier failure stays
  evidenced; after a replay it is reused through its link or fresh; the recovered run must reach exactly the last
  verified state, with the same assignments. No retry or exclusion policy is chosen.
- The result reports integrity by check apart from the trust limits no check can close (the plan and the submission
  record as supplied; records rewritten consistently with their seals; provider-side requests).
- Correction of the first S7 candidate: a failed run's boundary is proved by the chain check and its
  replayed fields, never assumed - no credit beyond the last proved step, an unproved start "unavailable"; each
  decision is attributed by its own map, moment and item (two roles due together); a recovery is proved - its
  identity (the same run for a retry, a replay of the failed run), the failed run's attempts kept, the decision
  inventory complete, links resolving to the same task with the same result, the recovered run reaching the
  boundary with its first transition proved; an in-place recovery is named only from the run's chained seals, so an
  ordinary transport retry no longer explains a failed receipt; receipts, embedded status, manifests and sources are
  reconciled in any order and readings must be complete; a fresh decision whose request was reused (a replay
  recovery) verifies with the link checked; every replayed field of every step and every collector is compared;
  the plan is checked against what ran - the admitted state, the requests actually sent (hosted requests without
  settings verify), the resume checkpoints and lineage, and every run's cast (a continuation submitted under another
  cast is found); malformed records fail only their run or world, with the check named.
- Second correction: an in-place recovery is established only from the run's own consistent finish chain and
  attempts in their own order at usable times ("not established" otherwise, never a recovery); recovery credit
  rests on the actual decisions and attempts - the input failed and the recovery completed, the failed run's work,
  attempt history and finishes kept exactly by a retry, Gleitzeit's verdict on each model decision's task, scripted
  decisions on their own item, result and link, a disputed history denying the credit that depends on it; a
  supplied account is compared with the one the failed run proves; each model role's request is found from the
  cast and checked whatever its recorded method; a replay's run verdict follows every reuse link.
- Third correction: one execution-evidence rule for every completed task in the full verifier, the run verdict and
  the recovery helper (typed, counted, ordered attempts with their workers and times; reused tasks without a local
  execution; an execution id for one attempt of one task); replay origins reconciled and every reuse link proved
  through the immediate parent and the ultimate supplier, unavailable where a run on the path is not supplied;
  duplicate task names and ids disputed rather than indexed; a supplied account compared in its own fields; another
  producer's records are unavailable on this host, not failed, while independent defects still fail.
- Fourth correction: attempt times of mixed forms (an offset on one end, or beside the attempt before) are a named
  failure, checked before any ordering; the task state's attempt counter is an exact count (a whole number, or the
  engine's decimal text compared as text); a supplied replay source is validated before its tasks are read.

**Adjudication, isolation and completeness**.

- The engine task joins a moment's decision records to the pre-step state's keys before anything is reduced: exactly
  one correctly bound record per key, or the step is refused and nothing is committed (before: a missing record was
  applied as no action). The course passes each map's role to the engine task - one more input, no task name changed.
- Each key's original proposal, adjudication input, applied action and reason (the scenario's and the rejection's)
  are recorded apart; a rejection is null, its text never read; one consequence per key.
- One trajectory completeness check, used by `run_world` and the experiment runner alike (`planspiel.trajectory`):
  `run_world` now refuses a broken chain, a repeated prefix and a missing final step it accepted before, and accepts a
  run with skips when the evidence is complete; the runner refuses skips with incomplete evidence.
- Observation isolation is tested (another actor's private facts and hidden truth do not reach a request; a visible
  fact does) - it held already.
- Before the kernel each record must agree with itself (status, ids, proposal or null, stage and reason, prompt hash,
  an exact-int moment; a script's action again from its policy): a model decision without its prompt hash is now
  refused (before: committed, marked unavailable). The completeness check binds each model decision to its own task
  by the collected task ids, compares the loop's course result with the final step and requires the due results and
  each decision at its due position, its kind as collected and its agent the assigned one; on a current run all four
  adjudication fields with a coherent stage.
- A run is never continued, or returned as a prefix, unless it took an unfinished world on by at least one decision
  (the first run too), holds no evidence of a moment beyond its last step (completed later model work included)
  and - unless the world ended - holds exactly the moments of the capacity K it was submitted with.

**Checkpoint branches.** A scientific branch starts fresh from the original's verified state after decision k
instead of replaying the original's first run.

- One global cut, `k = max(1, min(n - 1, round(d * n)))` on the original's actual moments: a world longer than one
  run is branched wherever k lies, no longer clipped to its first run - a changed placement against 0.5.4 for such
  worlds (the same k for worlds that fit one run).
- Before either side of a pair is submitted, the original's ordered runs are read back and verified, the state
  after k is located inside its own run and reconciled with decision k + 1, the target bound, both sides' capacity
  planned; nothing of the prefix is submitted or decided again. The full rerun starts only after the branch
  succeeded. Requests that cannot be placed are withheld visibly, with their reasons (E2 fails).
- Rows and summaries: method `checkpoint_branch` (before: `replay_branch`), `placement`, `inherited`,
  `inherited_moments`, `fresh_suffix`; E2 checks the shared history and a fresh suffix instead of Gleitzeit's
  reuse of the prefix, and the applied intervention; E4 is descriptive, newly executed work only. The plan names
  the method (`branch_method`) and counts `branch_checkpoints` / `intervention_checkpoints` (before:
  `branch_replays` / `intervention_replays`), so a plan approved for the replay method no longer matches.
  Historical results are read as recorded.
- Before spending, the original is verified as one chain against its own row - starts, producers, lineage,
  numbering, records, decision results, provenance, every transition again from its recorded decisions - and each
  branch segment is established before its continuation and before the full rerun; an unanswered read stops the
  pair with its ids. Interventions bind the compared role's own keys at k + 1 and name them in the spec
  (`A!k|<key>|<key>=action`, keys escaped exactly): both sides force only those keys - with `decider: all` a
  rerun no longer forces a key newly due (a changed result against 0.5.4 when eligibility diverges); the outcome
  is read per target from forced provenance, so a coincident scripted answer is no intervention and a normalised
  default is. A role with no decision at k + 1 is withheld with nothing spent. E3 covers every original run; E4
  counts a pair only when its own E1, E2, E3 and E6 evidence holds (each exclusion by reason) and names unmeasured
  costs `unknown`; export and Studio refuse a prefix under other run ids.

**Decision provenance**.

- Every decision a record applies names its actor, role, moment, kind, the observation it saw (digest) and the
  applied action; a model decision binds Gleitzeit's decision id, its actual task and producer, Gleitzeit's prompt,
  form and answer hashes and the answer's transformations - no copy of the answer, truncated or not; a scripted
  decision its policy, a forced one the supplied action. The engine step recomputes observations and rebuilds
  model prompts from the pre-step state before it draws. `provenance.binding_problems` tells verified bindings from
  mismatches and from unavailable evidence: the exact decision task through its iteration and map index to the due
  item, every recorded field compared type-sensitively with the task's decision, never an exception or a verified
  default; evidence present with its exact JSON type on both sides before it is compared, both copies within
  Gleitzeit's record there and equal (null included), the answer state and the route's endpoint per the contract,
  decisions without an answer text unavailable (no original hash or length; the derived hash per route: none
  locally, the empty display's when hosted), an explicit null applied action distinct from an absent one, task names exactly as emitted, verdict keys of a text actor and an int moment with
  duplicates of different evidence a mismatch; its scope stated (`VERIFIED_SCOPE`, including what needs the
  expected inventory);
  `transformations_by_model` counts per model, rejections included. `read_back` must be an exact bool.
- **Compatibility:** the provenance in `record["agents"]` gains fields (the earlier keys stay); a forced decision's
  provenance is `agent: "forced"` with its `action` instead of `policy: "do:..."`; `agents.model_provenance` (the
  0.5.4 helper, unused by any decision path) keeps no answer copy. No dataset table or field changed.

**Producer identity and compatibility before new work** (S5, first production change).

- **Sampling protocol 1, written explicitly.** Every engine identity carries `sampling_protocol: 1`.
  `identity.protocol_of` reads it; a record without it is protocol 1 only when its producer is a verified release
  (0.5.3 or 0.5.4: version, simulation digest and source digest together). Development builds from before the
  field, the Studio fixtures and a version alone are refused at current intake with their reason; their pinned
  historical verification is unchanged. `same_engine` and the frozen identity compare the protocol.
- **Checks before new work.** Every Planspiel task of a graph checks its worker against the client's horizon
  contract, simulation digest and protocol before it draws; the start records its producer. A continuation needs
  its checkpoint's verified source, a replay its verified original - both checked before planning or submission.
  The analysis and the export refuse unreadable or mixed producers, also with an engine override, by one rule:
  a recorded start producer is always compared; release-recorded worlds with steps are read by their steps. An
  identity with the field needs its whole core and exact types. A continuation's lineage must agree with its
  source, which records whether it was read back from the producer or declared by the caller.
- **Compatibility:** `branch.encounter_from` and `capacity.plan("restored", ...)` now require `source=` (from
  `branch.source_from` / `branch.checkpoint_source`); replays of runs made before this change are refused (their
  start records no producer) - rerun from the seed instead; Studio snapshots taken before this change must be
  taken again (the frozen identity gained the protocol); `runs.jsonl` records, export manifests and Gleitzeit task
  inputs carry the protocol and the triple (no public dataset table or field changed). Tests that built restored
  graphs or fake runs without a source or a recorded start were updated (superseded), not weakened.

**Model agents: identity and answer contracts.**

- **One identity rule for model selectors.** A model agent is named by its selector, `ollama:<model>` or
  `openai:<endpoint>/<model>`, and Gleitzeit's public `decisions.parse_selector` decides its identity or refuses
  it: no provider is guessed, an endpoint is a configured alias and not a URL, and a model name may contain
  further slashes. The rule applies at every entry point: the command line, the workflow, casts, experiment
  agents, casts and branch alternatives (`planspiel.selectors`). Planspiel's own syntax around a selector is
  unchanged (scripted policies, switches `A>B@k`, interventions `A!k=<action>`), and so are its restrictions;
  `>`, `@` and `!` inside a selector are refused as ambiguous.
- **A model agent is named by its backend's route, not by a location.** An Ollama server can be remote and an
  OpenAI-compatible server can run on the same machine; an endpoint alias such as `local` is the operator's
  name.
- **OpenAI-compatible model agents are recognised, not run yet.** "This version of Planspiel cannot run an
  OpenAI-compatible model agent yet": refused before anything is submitted, and never run as Ollama or as a
  scripted policy. Before, such a selector was taken for an unknown policy name.
- **Every model agent is non-deterministic** for the repeatability checks, whatever its backend, and each model
  role counts once in the execution bound. Before, only `ollama:` agents were recognised.
- **Answer contracts for model agents** (`planspiel.contracts`). A role's contract is its declared action form,
  or - for the two older built-ins without `ACTIONS`, illness_x and illness_y - the versioned
  contract `legacy-actions/1`: an object with an `action`, and `hours` (1-12) only with `wait`; a number in
  illness_x, an integer in illness_y; an omitted `hours` gets the scenario's default from
  `validate`. A schema refusal, the kernel's ruling (an invalid action waits one hour, with its reason) and
  default application are kept apart. Scripted policies and `validate` are unchanged.
- **Tightenings on the model route** (scripted routes unchanged):
  - a model agent whose role has no declared form - no `ACTIONS`, an empty `ACTIONS`, or only other roles
    declared - is refused before submission, except for the two built-ins under `legacy-actions/1`; a role
    declared without fields is a declaration error;
  - a conditional field (`when`) is refused for model agents: no equivalent rewrite is proven, and no field is
    dropped to make the form sendable;
  - under `legacy-actions/1`, `hours: true`, extra keys and `hours` with another action are schema refusals,
    where the kernel alone would apply or ignore them;
  - the answer form and the model settings are checked with Gleitzeit's public `decisions.preflight` for the
    selector's route before submission: a setting of the other route, or of the wrong type, is refused. A model
    agent given without a role decides for every deciding role, and each role's form is checked; the settings are
    checked before submission even when a form depends on the world's state;
  - model settings must be a JSON object (`false`, `0`, a list or a list of pairs are refused).
- **Every model decision through Gleitzeit's model decision.** A model agent's decision is made by Gleitzeit's
  public `gz.model_decision`, in the same course for initial and restored worlds: the request is checked before
  the model call (a refused item makes no call), `strict-v1` governs and `compat-v0` is recorded beside it, the
  action form is sent as the provider's constraint, Ollama's `think: false` stays explicit, and the whole decision
  is kept as evidence. Only Gleitzeit's status decides: an accepted decision gives its proposal, a rejected one
  (completion, syntax or schema) gives the engine nothing - a legal-looking text in a rejected answer is never
  executed. Planspiel no longer reads model answers itself; the 0.5.4 decision form is gone.
- **OpenAI-compatible model agents run** (`openai:<endpoint>/<model>`, an endpoint alias configured on the Gleitzeit
  workers), through the same decision as Ollama agents.
- **Several model roles at once.** Casts with two or more model roles - one selector shared, or different routes -
  build and run. At 0.5.4 they did not build ("Task name 'agent' is used twice").
- **Task names, one rule for every role** (`planspiel.names`): per role `due-…`, `model-…`, and in a model map's body
  `prompt-…`, `form-…`, the decision's steps `agent-…_request`, `_model`, `_read`, `_check`, `agent-…` and `bind-…`,
  with an injective role token, so no role's names collide with another's (`red` and `red_model`) and inserting a
  role changes no other role's names. Scripted maps keep their 0.5.4 names (`decide`, `decide_<role>`) wherever
  Gleitzeit accepts them, and use `scripted-…` otherwise. Readers accept both name generations; recorded runs are
  never rewritten.
- **A deciding role's name is at most 64 UTF-8 bytes**, whatever its agent (scripted or model, shared or in a
  cast): checked when an experiment is validated and before a world is submitted, initial or restored.
  Compatibility: a custom scenario with a longer deciding role name, which ran at 0.5.4 with scripted agents, is
  now refused - rename the role. Roles that do not decide (informants) are not limited.
- **A cast names exactly the deciding roles.** An explicit mapping `{role: agent}` with a deciding role missing,
  an extra role, or an agent for a role that does not decide (an informant) is refused before anything is built
  or submitted, naming the role; an empty mapping is a missing assignment wherever a role decides. The shared form
  - one agent for every deciding role - is unchanged. Compatibility: this tightens 0.5.4 on the direct workflow
  routes (`encounter`, `encounter_from`, `run_world`), which ran such mappings - a role left without an agent
  meant a world that could not end, or a decision made by nobody; extra keys were ignored. Experiments, whose
  constructor already refused them, are unchanged.
- **Settings bound to roles** (`planspiel.settings`; [api.md](docs/api.md), **Model settings**). `options` takes a
  role's own settings (`roles: {role: {...}}`), an agent selector's (`"<selector>": {...}`) and the flat 0.5.4 form;
  for each setting the first level that names it decides - role, agent, flat (Ollama roles), then `think: false` for
  Ollama roles - and `null` means "not sent", over every lower level. One selector can serve two roles with different
  settings. Each role's settings are checked by Gleitzeit for its route before submission, naming the role; two
  values for one key at one level in an experiment file or `--options` are refused. Every decision records its
  role's settings and where each came from. **Compatibility:** flat settings are the Ollama form - they no longer
  reach an OpenAI-compatible role (0.5.5's earlier development line forwarded them), and an OpenAI-only name in them
  (`max_tokens`) is refused; give an OpenAI-compatible agent its settings under its selector or its role.
- **Declared keys on the direct graphs** (S4b correction after the follow-up). `encounter` and `encounter_from`
  derived the scenario's declarations only when `keys` was omitted entirely: `{}`, a `None` entry or a partial
  dictionary erased them, a model with no declared maximum built, and a shared scripted map could exceed
  Gleitzeit's maximum map limit - each could reach a model request. Now each role inherits the scenario's maximum
  unless a whole number overrides it, and the planner's refusals hold on the direct paths before the graph exists.
  **Compatibility:** direct callers that passed `keys={}` or `None` entries to lift a declaration get it applied
  (or refused); unknown roles, informants and non-string names in `keys` are refused, and so are non-string role
  names in `max_pending` (formerly an internal TypeError on the planner and `run_world`). A direct model graph for
  a scenario without `MAX_PENDING` now needs `keys` for that role.
- **Model decisions, attempts and provider requests told apart** (S4b follow-up). `execution_bound` and Studio's plan
  gave the logical model decisions as "provider requests" - wrong once Gleitzeit retries a model call (a recovered
  HTTP 500 makes two decisions and three requests). Now: `model_decisions_at_most` (that count), a conditional
  `model_attempts_at_most` (3 attempts per model task under Gleitzeit's default retry policy, with the assumption
  stated) and `provider_requests_at_most` - unknown with the reason whenever a model is in the plan, 0 only for a
  provider-free plan. Studio's snapshot and approval say which is bounded, conditional or not bounded.
  **Compatibility:** `provider_requests_at_most` no longer carries the decision count; read
  `model_decisions_at_most` for it.
- **Run capacity inputs, completed** (S4b follow-up). A scenario's own `MAX_PENDING` values are validated like a
  caller's (whole numbers from 0 to 1,000, naming the source and role) before any arithmetic, so a malformed
  declaration is refused instead of giving a negative bound or a loader failure; `limits` and `max_pending` are
  read once into plain data at each boundary (a dict subclass can no longer lose a validated cap); `run_world`
  refuses an explicit `None` for `max_runs` and `max_moments`.
- **Run capacity, corrected** (S4b correction). A world allowed to continue must fit a restored moment as well as an
  initial one before anything is submitted (`capacity.plan_world`); an experiment checks every seed (bounds can
  depend on it) and every planned cast before its first job; `execution_bound` uses each map's declared bound for
  each configuration (two reviewers of one role: two decisions, not one); a shared scripted map keeps each role's
  declaration (checked per role at each moment; 1,001 never hidden by an undeclared sibling); a runtime capacity
  refusal - also on a continuation - is in the experiment's incomplete row with its task and run, and a Gleitzeit
  run-limit failure is told apart. **Compatibility:** `max_moments`, `gleitzeit_max_moments`, `max_runs` and
  `limits`/`max_pending` values must be whole numbers as given (`true`, `2.0`, `"3"` refused, also in experiment
  files) and `limits`/`max_pending` mappings; `max_moments` above `gleitzeit_max_moments` is no longer refused (both
  are caps; the 0.5.4 rule and its test are superseded); a world allowed to continue whose restored moment cannot
  fit is refused up front instead of after its first run - give it `max_runs: 1` or raise the cap.
- **Run capacity** (S4b; `planspiel.capacity`). A Gleitzeit run now holds K complete decision moments computed
  for its cast and world - per path (the initial run, each restored continuation) from the definition built and
  Gleitzeit's fixed-profile limits (`gleitzeit.limits.DEFAULTS`): `K = min(max_moments, 90, I, K_v, K_t)` - by one
  function for `run_world` and the experiment runner, recorded with each run (`capacity` in the rows). Scenarios
  declare the most pending decision keys per role (`MAX_PENDING`; the built-ins and declarative models do); each
  moment checks its keys before the map expands (a named "Planspiel capacity refusal"). Refused before submission:
  K < 1, a model agent without a declared bound, a declaration above 1,000, a world `initial_state` refuses.
  Experiments take `limits` (caps that only tighten) and `max_pending`. **Compatibility:** `max_moments` and
  `gleitzeit_max_moments` are caps now - a run may hold fewer moments (e.g. 66 with two roles' maps, from the
  version limit), so a long world may need more runs; a custom scenario needs `MAX_PENDING` (or `max_pending`) for
  model agents; `run_world` and the command line refuse a world the scenario's `initial_state` rejects (the
  illness_x shorthand is not every scenario's) instead of failing in the run.
- **Settings checks, completed further** (S4 correction 3). A YAML merge is recognised by its resolved tag only: a
  quoted `"<<"` or `!!str <<` is an ordinary key (a role may be named so), and two values under it are refused.
  Without deciding roles, a named flat setting is refused whatever its value, `null` included, and `settings.plan`
  is empty. `planned=` is read once - a list's or tuple's own contents - and other containers are refused.
- **Settings checks, completed** (S4 correction 2). A key written twice with two values inside a YAML merge source
  (a merged mapping or sequence, a nested merge, an alias, a mapping merged into the top level carrying `options`) is
  refused like one in `options:` itself; YAML's merge priority and explicit overrides are kept. A scenario without
  deciding roles is no model target: non-empty settings there are refused (a shared selector no longer stood for a
  placeholder role). Every cast in `planned=` must be a valid cast before it can make settings eligible.
- **Settings must reach a model of the plan** (S4 correction B). Before the first submission, a non-empty selector
  block no role is assigned (a misspelled selector), a non-empty role block for a role a script always decides, and
  flat settings when no Ollama model is assigned are refused, naming the path - checked against a direct call's own
  cast, or an experiment's every compared agent, fixed cast and branching alternative. An experiment gives every
  graph it builds its whole plan (`planned`), so worlds, continuations and replays accept settings meant for another
  agent of the same experiment. **Compatibility:** such settings were silently unused before; remove them, or give
  them to a model the plan assigns.
- **Settings written twice are refused before either is used** (S4 correction A). Experiment files and Studio's
  experiment text share one reader (`settings.read_yaml`), which refuses a setting given twice with two values at any
  depth of `options:` and `options:` given twice at the top; the command line refuses a key given twice in
  `--options` and repeated `--options` that differ (argparse kept only the last). Values are compared as they are
  checked and sent: `false` and `0`, `true` and `1`, `1` and `1.0`, `null` and a value are different. Equal copies,
  reordered keys and YAML merge overrides stay valid; Studio refuses before a snapshot, the draft stays editable.
- **An agent is a string or a dict.** The direct workflow routes (`encounter`, `encounter_from`, `run_world`) take
  a shared agent name or an explicit dict `{role: agent}` - an ordinary dict subclass such as `OrderedDict`
  included, read as the dict itself. Any other representation (`UserDict`, `ChainMap`, `MappingProxyType`, ...) is
  refused with a clear error before anything is built or submitted; pass `dict(...)` of it. Before, the initial
  route expanded such an object without checking it, so an incomplete one ran.
- **Replay accounting:** a branch's executed agent calls count every reused decision once, model and scripted
  alike. Before, a branch with a model role counted only the model decisions as reused, so its executed calls,
  and the reported branch/full ratio, were overstated.
- **A recorded 0.5.4 model run is not replayed:** its decisions cannot be played back by the new decision, and a
  replay would infer anew instead. It is refused before submission; the run is still read and played back offline.
- **Agent names from 0.5.4 keep working.** The same model on both sides of a switch remains an experiment agent,
  and a scripted policy a scenario declares keeps its name even with a colon in it - in the role that declares it:
  another role's policies have no effect, and an agent given for every role must be valid in each. A name that is
  both a policy of its role and a valid model selector is refused as ambiguous.

## 0.5.4 - 2026-12-14 (Planspiel Studio, complete; the declarative core it builds on)

**Corrections (stabilization, release register "Planspiel 0.5.4 remediation plan"):**

- **F1 - previews are bounded per world, not per run.** A preview's `max_moments` limited each Gleitzeit run,
  while the world was continued up to `max_runs` (20) runs - up to 600 moments. Now a preview (the
  experiment's `preview: true`, set by Studio) has exactly one Gleitzeit run per world, at most 2 seeds and
  30 moments, no branching or interventions - refused otherwise by the runner itself. A world that does not
  end in its run is recorded as `truncated` (not completed), the summary counts truncated worlds, and no
  inferential comparison is drawn from a preview. The approval plan names agents, seeds, subjects per world
  and parameter combinations.
- **F2: the approval plan is an upper bound.** Before, the plan counted one run of `max_moments` per world,
  branches once (without their continuations or the convergence branch), and the model's default population.
  Now `experiment.execution_bound()` counts every job the runner can start:
  - originals;
  - replay branches and full reruns, the convergence alternative included;
  - intervention jobs.

  Each job may have up to `max_runs` runs, each run up to `max_moments` moments, and each moment one decision
  per subject and deciding role, with each configuration's own population. The plan separates submitted
  workflows, logical decisions and provider requests (model calls). Where no bound can be given it says
  "unknown". With Gleitzeit 0.5.8 it states that it describes intended execution, because Gleitzeit 0.5.8
  may submit a workflow twice when a submission times out.
- **R4: an approval binds the plan that was shown.** The approve form carries the digest of the plan the
  snapshot's page showed. When the plan computed again at the approval is different, the approval is
  refused. Before, an approval recorded whatever plan was computed when the button was pressed.
- **F3: a snapshot's frozen code is enforced, not only recorded.** The snapshot's identity (version, horizon
  contract, simulation, analysis and application fingerprints) and its model (as the running compiler reads
  it) are compared with the running code:
  - on the snapshot's page and before an approval;
  - at Start, before the approval is used up;
  - by the runner itself before it submits anything (`--frozen-identity`, exit 3: nothing submitted,
    nothing written).

  On a difference a new snapshot is needed, and the reason is shown. Snapshots taken before 0.5.4 lack the
  horizon contract and need a new snapshot. They stay readable.
- **F7 and F6: an execution's lifecycle, and its time limit, outside Studio.** Before:
  - the approval was used up before the start was prepared;
  - "running" was recorded before the launch;
  - two starts in the same second collided (time-stamped folders);
  - a preview's time limit lived in a thread inside Studio, so it ended with Studio, and it only killed the
    local runner. Gleitzeit runs it had submitted went on, while Studio said "stopped".

  Now each Start has its own execution id and folder, and is checked and prepared before the approval is
  used up. A detached supervisor (`planspiel.studio.supervise`) starts the runner, writes the status
  (`launching`, `running`, then `completed`, `failed` or `timed_out`, with a heartbeat), records launch
  errors, and enforces the time limit itself. The runner notes every Gleitzeit submission before it is sent
  and again with its run id (`--submissions`). At the limit the supervisor stops the runner and confirms
  each submitted run ended, cancelling it if needed. Anything it cannot confirm is reported unresolved, and
  a submission without a run id is reported with an unknown outcome. Studio shows a supervisor that stopped
  reporting as `unknown`. An approval still starts at most once, and an uncertain outcome is reported, never
  retried.

  After the Group B review (GB-1 to GB-4):
  - **Every end accounts for every submission,** not only the time limit. Whether the runner finished,
    failed or was stopped, its recorded submissions are resolved: confirmed ended, cancelled (previews),
    possibly still running (full runs are not cancelled), unresolved, or of unknown outcome.
  - **The collection timeout is recorded.** The runner records how its wait for each run ended, so a run it
    gave up on after 3600 s is disclosed, not counted as done.
  - **While resolving,** the status is `resolving`, with a heartbeat from its own thread, and the whole
    resolution has a 300 s limit.
  - **An interrupted Start** (`preparing` or `launching` with no supervisor report) is shown as such, with
    the approval's state taken from the approval store.
  - **The submission record's intent** is on disk before a request is sent. A death after sending leaves
    the submission's outcome unknown, and a line cut short never erases it.
  - **Final statuses** are Gleitzeit's own: `timeout` is not final, and `completed_with_failures` is.
- **F4: coherent draft revisions.** A save wrote its four files one by one in place, and a read took no lock.
  An interruption, or a reader during a save, could see the new source with the old metadata or experiment,
  and a snapshot could freeze such a mix. Now each revision is an immutable folder, written in full and
  synced, then published by replacing one pointer file atomically. Readers and Snapshot use one revision
  throughout. A revision left unpublished by an interruption is set aside by the next save. Drafts saved
  before 0.5.4 stay readable and are migrated on their next save. Before freezing, the saved model must
  correspond to the saved source.
- **R2: a submission whose outcome is not known is said to be so - and Gleitzeit 0.5.8's duplicate
  submissions are a known limitation.** Gleitzeit 0.5.8's client sends a request again after a timeout, a
  connection error or a server error, so a submission may create a run more than once. Exactly-once
  submission is not guaranteed with that version, and Planspiel adds no retry of its own. A failed
  submission is now recorded as of unknown outcome. Its world reports "outcome unknown - check Gleitzeit
  before resubmitting", and the submission is never sent again. Gleitzeit 0.5.9's `OutcomeUnknownError` is
  recognised by name; 0.5.4 does not depend on 0.5.9. Before, such a world showed only the bare error.
- **R3: the dependency floor is the tested version:** `gleitzeit>=0.5.8` (it was `>=0.5.6`, which 0.5.4 was
  never tested with).

- **F9: the horizon contract 2 - results can change.** Until 0.5.3 the kernel checked the horizon *after* an
  event:
  - the first event after the horizon H was still handled, which could change the final state and moved the
    clock past H;
  - when several events fell at exactly H, only the first was processed;
  - `first_moment()` (worlds nobody decides in, and every world's start) did not check the horizon at all.

  Now `first_moment()` and `step()` share one event loop, and so do continuations, replay and branches:
  - every event at t <= H is processed in queue order, including events created at H;
  - no event after H is handled;
  - nobody is asked to decide at H;
  - a world ending by the horizon has its clock at H, so outcomes are evaluated at H;
  - more than 1,000,000 events at one minute is an execution error;
  - declarative periodic operations include H.

  The simulation fingerprint changes, and the engine identity records `horizon_contract: 2`. Reference worlds:
  245 of 740 end differently, each only by further events at exactly H
  (`docs/validation/0.5.4-remediation/reference-hashes.md`).

  **Earlier results:** worlds recorded by Planspiel 0.5.3 and earlier (no `horizon_contract` in their engine
  identity) are labelled "legacy horizon semantics" in Studio, in reports and in dataset exports. They are
  still read and their identities are unchanged, but they are not replayed under contract 2. **If you have
  results from 0.5.3 or earlier, assess whether the defect affected them.** Check each of these:
  - **An event after H was handled:** the first event later than H changed the state, and the clock ended
    past H.
  - **Several events at exactly H:** only the first was processed; the rest stayed in the queue.
  - **Repeating declarative operations at exactly H** (`every(...)` updates, measurements, events): contract
    1 never scheduled them, so they are missing from an old world *and* from its queue. Unlike the other two
    defects, they cannot be seen by looking for queued events at H.
  - **The final observation time:** a world that ended by the horizon has its clock at H under contract 2.
    Under contract 1 it was the time of the last handled event, possibly past H. Time outcomes cut off at
    the end (for example time in system for subjects still present) were measured to that clock.
  - **Decisions due at or after H:** within a step, contract 1 already ended the world and asked nobody.
    But a world's start (`first_moment()`, and `illness_x`'s own copy of it) did not check the
    horizon. A world whose first decider became due at or after H was asked, and that decision was applied
    past H. Under contract 2 nobody decides at H.
  - **Worlds without decisions** (`first_moment()` runs them whole): the horizon was not checked at all, so
    such a world ran through every event in its queue, however far past H.

  The other ends are unchanged and apply to both contracts. A world that runs out of events before H ends at
  its last event, so subjects still present are censored there, not at H. The order of ends is in
  `docs/api.md`. The archived validation results are labelled historical (`docs/validation/README.md`).
- **F10: unmatched subjects - classifications can change.** A paired comparison now reports, each in its
  own unit:
  - *outcome missingness*: missing outcomes among subjects both agents have;
  - *execution missingness*: worlds not complete under both agents, counted in worlds;
  - *population mismatch*: subjects of completed worlds present under one agent only.

  Before, the classification ignored the last two for comparisons of agents. Execution missingness or a
  population mismatch now puts a comparison **outside tested conditions**:
  - the estimate over the shared subjects stays, as a descriptive result;
  - no validated interval is reported and no direction is asserted;
  - the estimand is unchanged;
  - `tested.reasons` gives machine-readable codes and counts.

  The analysis fingerprint changes. A result analysed before 0.5.4 may have been reported "within" although
  subjects were unmatched or worlds lost; its `denominators` show whether that happened.
- **F5: varied parameters and declared policies.** The behaviour stays, and is now documented: a declared
  policy reads the model's *default* value of a parameter, never a world's varied value (blinded), and
  observations never carry parameters. An experiment that varies a parameter a declared policy reads is
  now **refused** unless it lists that parameter in `fixed_policy_parameters`, acknowledging that the policy
  keeps the default while the world varies. The acknowledgement is recorded with the run. A name that is
  not both varied and read by a declared policy is refused, so it is no general bypass. A separate schema
  for policy configuration is a later release.
- **F8: the numeric invariant of expressions holds everywhere.** Every number a declarative expression reads
  or produces is finite and at most 1e15 in magnitude. That covers numbers written in it (checked when the
  model is built), parameters (when declared and when a world sets them), and at run time every value read by
  name and every unary, function and node-function result. Before, `x < 1e999`, `min(1e20, x)` or a
  parameter of `inf`, `nan` (silently false in every comparison) or `1e20` passed validation and reached
  comparisons and conditionals unchecked. Such models and experiments are now refused. Valid trajectories are
  unchanged.

The declarative core (decision 0029):

- **The canonical model binds its declaration order** (`model_schema: 2`, `order`): the compiler
  evaluates nodes, hooks, interventions, outcomes and an action's fields in declaration order, and
  canonical JSON sorts keys - two models declared in a different order, behaving differently, had
  one digest. Now they have different digests; a spec read back from JSON is compiled in its recorded
  order. The digests of declarative models change; a model recorded before 0.5.4 (no
  `model_schema`) keeps its recorded digest and does not acquire the order guarantee.

- **Expression bounds**: every number an evaluation produces, intermediate results included, is
  finite, real and at most 1e15 in magnitude; a power is refused before it is computed when it would
  exceed it (`10 ** 10 ** 10` no longer hangs the interpreter); arithmetic on numbers and booleans
  only (`"a" * n` no longer allocates). Constant parts are checked when the model is built, the rest
  at run time. Deterministic; tested at the boundaries (`tests/test_expr_bounds.py`).

- **`Model.from_spec`**: a declarative model rebuilt from its canonical JSON through the same
  constructors; its digest must equal the spec's. Native and rebuilt models give identical
  trajectories (both declarative references, every policy, several world shapes and seeds). Hooks are
  code - passed in, never taken from a spec.

- **Declarative scripted policies** (`Model.policy(name, role, fields)`): a policy in the model's own
  language - each field of the role's available actions an expression over what the role observes and
  the parameters; hidden nodes, random draws and node functions are refused when the model is built.
  Part of the model and its digest; no Python and no LLM needed to test or compare a model. Declared
  twins of declarative_reference's Python policies give identical trajectories; against an
  independent oracle written from the specification (no Planspiel code), 960 subjects agree, and a
  policy with the opposite rule is caught in every world.

- **Carried declarative models**: an experiment may name a model file (`scenario: model:<path>`);
  every Gleitzeit task receives the canonical spec as its scenario and compiles it in memory - no file
  on the workers, no code: hooks refused, policies declared, every constructor check again, the digest
  reproduced, expressions bounded, and the model's size bounded before it is built (1 MB, 500 parts,
  ten-year horizon, 100,000 periodic opportunities per subject). The summary records the model;
  Studio replays it from there. CI's live job runs one (`experiments/ci-carried.yaml`).

- **Parameter variation** (`parameters: {name: [values]}` in an experiment): a declarative model's
  parameters as further world axes for sensitivity analysis. Each world's values are in its scenario
  (so in every record's `scenario_hash`) and its effective model's digest in `runs.jsonl`
  (`model_digest`); worlds are paired only with the same values, each combination is a stratum.
  Checked subject by subject against the independent oracle - the varied model, and every stratum's
  paired difference. Declared policies read the model's declared values, never a world's varied ones.
- **Experiment metadata** (`description`, `research_question`, `authors`, `tags`): in the summary and
  at the top of the report; descriptive, part of no identity.

- **Runs go to the configured Gleitzeit**: every submission (experiments, worlds, continuations, the
  branch demo, the dataset export) passes `GLEITZEIT_API_URL` as `api_url` - Gleitzeit 0.5.8's builder
  ignores the variable and went to localhost:8000 (its F12, fixed in Gleitzeit 0.5.9), while Planspiel
  verified the runs at the configured address. A source check keeps every new call site honest.

  **Affected: Planspiel 0.5.3 and earlier.** With `GLEITZEIT_API_URL` set to anything but
  `http://localhost:8000`, runs were submitted to localhost:8000 while reading and verification used the
  configured address. Archived results checked: experiment outputs do not record the Gleitzeit address,
  but check E6 verifies every run at the configured address - a run submitted elsewhere is not found
  there and E6 fails. Every archived result that ran through Gleitzeit has E6 passed for every run
  (the causal reference c0918fb and 116acf7: 350 / 350 each; its negative control 116acf7: 20 / 20; the
  Studio fixtures from CI-dataset runs: 54 / 54), so their runs were submitted to and verified at the
  same server - none is affected. The ADEMP benchmarks and the queueing benchmark do not use Gleitzeit;
  the 2026-12-08 pilots predate E6 and ran against the default local server.

Planspiel Studio - authoring and access (decisions 0029, 0030):

- **Drafts**: declarative models written in Studio - one native source text, three views (Visual,
  Source, Split); the source read with `ast`, never executed; model -> source -> model lossless by
  digest; *Validate* static only (the model's checks, the carried-model limits, problems with their
  lines); visual edits rebuilt through the constructors, invalid ones refused; *Save* with revisions,
  atomically inside Studio's workspace - symlinks refused, also one placed between check and write.
- **Access**: Gleitzeit's single token - log in once; a signed session cookie (never the token);
  every write from Studio's own pages with the session's CSRF token. Sessions are stateless: change
  the token to end them all.
- **Running a draft**: snapshot -> approval -> start, each an explicit POST. A snapshot freezes the saved
  draft's model and experiment with the code's identities (named by its hash, immutable, duplicates
  found); an approval names exactly one snapshot, its kind (a bounded preview or the run) and the plan
  shown - worlds, Gleitzeit runs and model calls at most, the Gleitzeit address; a start uses the
  approval up atomically and runs the experiment runner as a separate process against the configured
  Gleitzeit. Every world's first run carries the snapshot's hash as an input (`admit`'s `snapshot`);
  `experiment.yaml` and `checks.json` name it (`--snapshot`). A Runs page follows them.
- **Code and JSON**: JSON shows as a tree with + / - (the JSON tree of Gleitzeit's UI) or as formatted
  text in colours, one switch for the page, kept; the experiment as run in colours; the draft's source
  and experiment are code editors (CodeMirror 5.65.2 with its Python, YAML and JSON modes, shipped with
  the package with its MIT licence - nothing from a CDN); without JavaScript, plain text as before.
- **Editing safely**: the visual fields name the source text they were built from - after a source edit
  the visual view is out of date, *Apply* is off, and a forced apply is refused without changing anything
  (it used to write the visual values over the source edits); *Update view from source* keeps the source
  exactly as typed, asks before discarding visual edits not applied, and no longer sends the visual fields
  (it used to apply them too). Apply keeps the title and experiment typed on the page (they reverted to the
  saved ones). What is not saved is shown part by part (source, visual edits, experiment, title), the
  browser asks before leaving, and only a successful save clears it. The checks in two labelled lines:
  *This page* (model, experiment - the text being edited; marked out of date when it changes) and *Saved
  revision N* (its model, its experiment, snapshot readiness - by the checks *Snapshot* makes); *Snapshot*
  is off while anything is unsaved. The Split
  divider can be dragged.
- **World pages**: empty step panels in one line; the *verified* badge says what it covers - the
  observation hashes and resulting-state hashes checked, which decisions were replayed - and what not;
  the hidden truth's subjects closed, with a filter.
- Studio runs nothing new itself: previews and experiments go through Gleitzeit; a recorded world is
  replayed locally only to inspect it, every step and its observations checked against their hashes,
  the hidden truth marked as derived by replay.

Planspiel Studio (decisions 0027, 0029) - the read-only viewer, stages 1 and 1.1:

Stage 1.1 - an exploration environment, still read-only and computing nothing:
- **Experiment workspace**: Overview, Results, Worlds, Checks, Definition as tabs with their own
  addresses (direct links, reload, browser history); worlds filtered and paginated, `runs.jsonl`
  read as a stream.
- **Statistical figures** from the structured saved results: forest plots per comparison family
  and measure (agent-free conditions per stratum), outcomes per agent, interventions (descriptive).
  Only reported intervals are drawn - a suppressed one is not, the stored computed interval is
  never used; exploratory intervals dashed and labelled; each row carries the report's
  annotations (checked against `planspiel.report`).
- **World timeline** (decisions, events, resource transitions on the virtual clock) and a step
  inspector with the full record; observations from kernel playback; the hidden truth apart.
- **Counterfactual explorer**: an original and its branches, interventions and full reruns with
  their branch points and shared history; two recorded worlds side by side, the first difference.
- **Verification**: each run's own state (`not checked` for one not answered within the 60 s
  bound); the records read after verification bound to `runs.jsonl`'s start and final hash and an
  unbroken chain of steps (a difference is a mismatch).
- Tests: browser tests (Python Playwright, required in CI on 3.12); `tests/live/check_studio.py`
  in CI's live job (every kind of world, a corrupted one refused). Docs: `docs/studio.md`.

Stage 1:

- **`python -m planspiel.studio`** (extra `planspiel[studio]`): a local, read-only view of experiment
  results - the saved reports (standard and educational tabs), checks, worlds with links to their
  Gleitzeit runs, the experiment as run; a world's steps loaded from Gleitzeit (every source run
  verified) and played back by the kernel, with observations and the hidden truth shown apart; the
  packaged scenarios; the tested statistical operating conditions. FastAPI, Jinja2 and HTMX 2.0.11
  (vendored, 0BSD) - works offline, no JavaScript build.
- A world loads after its page (HTMX, with a loading state) and shows each run's own verification
  result - verified, pending (evidence still being sealed; Studio waits up to 20 s, only when nothing else
  stands in the way), unavailable, not found (the connected Gleitzeit does not have the run), mismatch,
  not checked (no answer within the load's bound of 60 s) - and nothing of the world unless every run
  verified. Each run is verified once (branch.history); the steps are read with the functions
  load_worlds uses, without verifying a second time. Pending and unavailable offer "Try again".
- Without a saved `summary-educational.md` the educational tab is `planspiel.report`'s rendering of the
  saved `checks.json` (labelled as such); a summary the renderer cannot read says so.
- A result folder that cannot be read is listed with its reason; a scenario that cannot be loaded is
  listed as unavailable with its reason; wide tables scroll, large records collapse.
- Studio is a layer: the core is unchanged and never imports it (tested); it computes no statistic,
  renders the reports as saved (Markdown with raw HTML escaped) and never writes into a result folder
  (tested). It listens on a loopback address only and serves only requests for a local host name.

## 0.5.3 - 2026-12-13 (computational identity)

The computational identity split (decision 0028); no new statistical method, no change to any result:

- **Three fingerprints** in every record and result (`fingerprint_schema: 2`): `simulation_digest`
  (everything that can influence a world, and every unlisted file), `analysis_digest` (the analysis
  and its reporting - `analysis.py`, `stats.py`, `conditions.py`, `tested_conditions.json`,
  `report.py`, `explain.py`, `validation*.py`), `application_digest` (the package version; the
  application layer, `studio/`, when present). The legacy `source_digest` is still recorded,
  unchanged.
- **Playback follows the simulation fingerprint**: a new report wording or a new package version no
  longer makes recorded worlds "another engine". Records from before 0.5.3 keep the legacy rule -
  nothing is reinterpreted.
- **A later report says whether it is the original analysis**: with other analysis code, the saved
  numbers and decisions are shown with this Planspiel's wording - "a rendering, not a reproduction
  of the original analysis"; for older results, "cannot be compared".
- **`planspiel.analysis`**: the analysis of an experiment, moved unchanged out of `experiment.py`
  (re-exported there - interfaces and result formats unchanged). Checked: every CI experiment run
  before and after the move gives identical comparisons, checks, intervention effects, outcomes,
  worlds and final states.
- Tests: the partition, the dependency boundaries (nothing a world executes reaches analysis or
  application code), the change matrix, legacy records, an installed wheel's fingerprints equal to
  the source tree's. Docs: `docs/identity.md`.

## 0.5.2 - 2026-12-12 (audit of 0.5.1: two correctness fixes; a stable baseline for research use)

- **Observed rarity of binary outcomes** (audit section 1): declared rarity still alone decides the
  tested conditions and the method; observed rarity is now a separate diagnostic again. When an arm's
  event rate is strictly below 5% or above 95% with fewer than 100 usable paired seeds and the outcome
  was not declared rare, the comparison keeps its prespecified estimate and interval, marks the
  interval (`interval_caution`) and asserts no `favours`; the report says why. Per arm, over the
  complete pairs, under the estimand; no complete pair: `unavailable`. In the structured results as
  `rarity`. Statistical methods, estimands and the tested-conditions table are unchanged.
- **Oracle independence** (audit section 2): the scenarios' own oracles (check E7) share the keyed
  draws, the risk function, the policies and the agent-spec parser with the scenarios - they are
  shared-code consistency checks, and the documentation now says so (README, docs/validation, with a
  table of what each reference shares). New: independent oracles for `causal_reference` and
  `causal_reference_shared`, written from their specifications with no Planspiel imports
  (`tests/reference/independent_oracles.py`), compared world by world, with pinned keyed-draw vectors,
  the specification's population targets and negative controls that perturb only the production side
  (policy, risk, draw alignment, agent-spec parsing) - the shared oracle misses the first three.
- **Archived experiments without Gleitzeit** (assessment revision 3): `planspiel.dataset` imports when
  Gleitzeit is not installed - reading an archived experiment's run list, playing a world back and
  exporting it work offline (tested in an interpreter where Gleitzeit cannot be imported); loading
  recorded worlds from Gleitzeit's run results and the export task need Gleitzeit by design. A
  Gleitzeit that is installed but broken is still an error, never a silent offline mode.
- `pyproject.toml` names the Gleitzeit version this release is tested with (0.5.8).

## 0.5.1 - 2026-12-11

- **The published package is tested as installed** (`.github/workflows/installed.yml`,
  `ci/installed-check.sh`): PyPI's release in a fresh environment, with the release's own tests (from its
  tag), a live experiment with E6, a dataset round trip and the tamper test - weekly, on every published
  release and by hand. Two modes: `pinned` reproduces the released environment
  (`ci/constraints/<version>.txt`, recorded at release), `latest` takes the newest dependencies,
  Gleitzeit included, to catch upstream regressions between releases. The check fails if Planspiel is
  imported from anywhere but the installed package. It is optional and the only check that needs a
  package index (a mirror via `PIP_INDEX_URL` works); the regular suite needs no network access -
  checked in a container without one (docs/README.md, "Developing Planspiel").
- **Reproducing the validation** (`docs/validation/reproduce.md`): every validation result with its
  commit, command, expected outcome and cost, and how to check a checkout's source digest against a
  result. Two results rerun from their commits reproduced every archived value exactly.
- **API reference** (`docs/api.md`): the scenario contract, the declarative model, every field of the
  experiment file and the analysis, agent specs, interventions, checks and dataset export.
  `tests/test_api_reference.py` checks every listed signature against the code and that every field
  is documented. Also corrected: `docs/scenarios.md` still called action-level interventions "not
  built" (they are, since 0.4.1); the tutorial's limits now name the one-task limit of worlds
  without decisions.
- **Fixed: reports of an installed release said "revision of the calculation unknown"** and linked the
  documentation on `main`. The engine identity now records Planspiel's version; without a checkout the
  methodology references link the release's tag, stated as such.

## 0.5.0 - 2026-12-11 (the first feature-complete scientific release - decision 0022)

Statistics reported within their empirically tested operating conditions:

- `planspiel.conditions` derives the tested operating conditions from the archived ADEMP results
  (ADEMP 1, 2A-D, 3 - never typed by hand) into a packaged table and `docs/validation/conditions.md`:
  per comparison, outcome, declared rarity, world sizes, estimand and method, from how many seeds the
  interval was adequate. A test requires the shipped table to equal a fresh derivation.
- Every comparison now carries its state against that table - **within** tested conditions (the
  recommended interval), **known inadequate** (the estimate only, by default), **outside** (the
  estimate; an exploratory interval, marked, only with `analysis.exploratory_intervals: true`) - with
  the reason and the evidence. "Favours" only within. Wording: "within empirically tested operating
  conditions" - matching seeds and world sizes does not make a scenario a tested mechanism.
- Continuous and count outcomes: the cluster t interval is primary (ADEMP 2B/2C), the percentile shown
  as a sensitivity analysis. Binary outcomes: the percentile, as before.
- Rare outcomes are DECLARED (`analysis.rare: [measure, ...]`), never read off the observed rates. A
  primary family (Bonferroni) is looked up as a family, with missing data as its own condition.
- Intervention effects stay descriptive: ADEMP 3 tested their intervals only under its own mechanisms.

Experiments without agents:

- A scenario in which nobody decides (`DECIDES = False`; a declarative model without actions is one)
  runs without agents: `agents` may be empty; agents, cast, branching and interventions are refused.
  Each world runs to its end in `initial_state` - one Gleitzeit task, no checkpoints between (documented
  limits: a long world is one long task, lost whole on interruption).
- `analysis.compare: {axis, reference}` compares the values of a world axis against a reference, paired
  by seed, one comparison per combination of the other axes - never pooled. The outcomes table lists
  each condition.
- Seed pairing is reported apart from counterfactual coupling: "established" only where the scenario's
  closed-form oracle (E7) passed for every world, "assumed" otherwise.
- An analytical agentless reference (`tests/reference/exposure_reference.py`, declarative, a test
  scenario): closed form, identical baselines across conditions, a no-effect control, stratified
  comparisons, a missing paired world, a dataset without decisions; live in CI (`ci-agentless`).
- `planspiel.checks` skips the malformed-action probe for worlds without decisions.

Fixed:

- **E6 failed on long runs with Gleitzeit 0.5.7** ("history (graph) not verified - no detail"):
  0.5.7 re-reads every record when it verifies a history - about 10 s for a 180-version run - and
  several at once exceeded the client's 30 s request timeout. Verification now has its own request
  timeout (300 s), a read error is asked again until the evidence deadline (`evidence_timeout_s`),
  and a run still unreadable then is reported with its error - never taken for verified.

- **Changed behaviour:** a comparison outside or below the tested conditions (e.g. fewer than 30 seeds for
  a binary outcome, fewer than 10 for any) no longer shows an interval by default.

## 0.4.1 - 2026-12-11 (released as part of 0.5.0)

Verification, after an independent audit:

- **E6 now requires the evidence, not only the graph.** Gleitzeit's history endpoint answers two things -
  the history's graph and the run's records against their seals - and Planspiel used to keep only the
  first: a run whose sealed records were changed while its history stayed intact still passed E6. Now a
  run is verified only when both are; E6 says which failed and why (graph, evidence mismatch with the
  changed tasks, pending, unavailable). Works with Gleitzeit 0.5.6, which already returns the evidence.
- Runs not sealed yet are polled together within a bound (`evidence_timeout_s`, default 150 s) and
  reported pending if still unsealed - never verified. E3 compares the graph only.
- The dataset export's source check uses the same verification and fails closed on any run not verified;
  `--deep` asks for the deep check (every value and file re-hashed) and fails rather than checking shallow
  when the client cannot. The manifest records the depth. Older manifests (a bare True/False) still read.
- A live test in CI changes a sealed task record behind an intact graph - E6 must reject it.
- docs/validation: what E6 verifies, and what an unsigned seal does not prove; the closed-form oracles
  described as independent of the queue and the pool, not of all code.

Action-level interventions - one decision replaced while the policy continues, do(A_k+1 = a):

- The agent spec `A!k=<action as JSON>` (all deciders due at decision k+1) or `A!k|<decider>=<action>`;
  A decides everywhere else. Gleitzeit reuses decisions 1..k unchanged (their inputs are the same).
  A model agent or a switch as A is refused before anything runs.
- `interventions:` in an experiment (`of_agents`, `depths`, `actions`, `decider: all | first`): each
  becomes a replay branch and a fresh full run, checked like policy switches (E2, E3) and by the
  scenario's oracle (E7); actions are checked against the role's form. The summary reports per action
  and unit (all deciders due, or one - different interventions, kept apart) how many worlds were
  eligible, rejected by the scenario in that state (with its reasons) and applied, and over the
  applied worlds the subjects whose outcome changed and the mean difference - descriptive, no
  interval yet.
- causal_reference's closed form covers interventions: replacing patient k+1's decision changes exactly
  that patient's outcome, by Y(a) - Y(policy). CI runs `ci-interventions`.
- Intervention effects are reported per world configuration as well, and the report says that an
  effect over applied worlds is conditional on application. Failed worlds (original or branch
  incomplete) are counted, not dropped; the outcome difference is reported for the recipients, their
  peers (interference) and the whole system.
- The closed-form oracles resolve an intervention for the decider of each moment: one naming another
  decider no longer applies to whoever decides then.

A second analytical reference, with interference - `causal_reference_shared`
([specification](https://github.com/leifmarkthaler/planspiel/blob/main/docs/validation/causal-reference-shared-spec.md)):

- Patients in pairs share one treatment slot (planspiel.resources): T_first = A_first,
  T_second = A_second (1 - T_first). Replacing the first patient's decision changes two outcomes - the
  direct effect on the recipient and the spillover on the other patient, both in closed form (e.g.
  -0.10 direct, +0.20 spillover: the intervention helps its recipient and harms the pair). Two slots
  (`slots: 2`) is the negative control: no interference.
- Its oracle (E7) checks every original, branch and full rerun from the keyed X and U and the agent
  spec, without the queue or the pool. Tests: exact potential outcomes, exact direct / spillover /
  total effects, identical disturbances across counterfactuals, allocation by the analytical rule,
  replay = fresh run, a no-op intervention, no interference between pairs. CI runs `ci-interference`.

- `docs/README.md`: an index of the documentation.
- README: the quickstart model laid out for reading, and the same world written procedurally in a
  collapsible block - a test takes both from the README and requires the same worlds.

## 0.4.0 - 2026-12-11

Declarative scenarios (`planspiel.model`):

- A scenario as a model - `baseline`, `state`, `measure`, `event`, `action`, `outcome`,
  `intervention`, `hook`, `reveals` - with triggers (`"start"`, an event, `"released:<measure>"`,
  `"decided:<action>"`, `every(...)`), compiled by `compile_into(globals(), M)` into the ordinary
  scenario contract. Event-driven: nothing is evaluated without a trigger; no global tick; no kernel
  change.
- A restricted expression language (`planspiel.model.expr`): parsed with `ast`, allowlisted nodes and
  functions, a dedicated interpreter (never `eval`), size bound, finite values.
- Randomness keyed `[subject, mechanism, opportunity, slot]` with the minute each value takes effect -
  the same disturbance for an opportunity under every policy; `--temporal --strict` passes for compiled
  models.
- Static checks before compiling: unknown names and triggers, effects on non-states, information (an
  action's `available=` reads only what its role sees), same-minute cycles. An action is asked for only
  while `available=` holds.
- The canonical model's digest is in `SCENARIO` (every record); every Gleitzeit run carries the model
  itself as a declared input of its first task (`admit`, `resume`), checked against the loaded module;
  the dataset manifest includes it.
- `declarative_reference`: the static binary treatment of `causal_reference`, checked against its
  closed form, an exact individual counterfactual, and a hand-written procedural twin with the same keys.
- `scenarios.load("treatment")` also finds a top-level module (a file `treatment.py` on the path) - a
  scenario next to where `gleitzeit serve` was started needs no package. Compiled scenarios carry their
  name in `SCENARIO`.
- README reworked around a quickstart: a declarative world, its checks and a Gleitzeit experiment (the
  quickstart model is tested as written in the README).
- A page "Two ways to write a scenario" (`docs/scenarios.md`): two worlds written declaratively and procedurally, side by side - a test takes both versions from the page and requires the same worlds and every check passed.

## 0.3.0 - 2026-12-11 (released as part of 0.4.0)

Resource lifecycle, bounded state and temporal integrity
([tutorial](https://github.com/leifmarkthaler/planspiel/blob/main/docs/tutorial-scenarios.md#a-bookings-life)):

- **Bookings have ids and a lifecycle** (`planspiel.resources`): `release` (an active booking ends
  early; later bookings keep their start), `cancel` (not yet started), `block` (breakdown,
  maintenance - overlapping bookings returned as conflicts, never moved), `move` (a unit's location),
  `available`, and `allocate_joint` (several pools, all booked or none; optionally one common
  start). `allocate` never books into a block. Operations name the booking, so a stale event cannot
  end the next mission.
- **Every resource operation is recorded** (`resource_ops` in the step record: op, booking, unit,
  minute, before, after, reason, result), like allocations; the dataset export verifies it on replay.
- **Bounded state:** finished bookings and blocks leave the state after every step. The runtime
  invariants check the state; `resources.history_problems` rebuilds each pool's timeline from the
  records - in the scenario checks (new check `resources`) and the experiment's E5, across all
  continuation runs and a branch's inherited prefix.
- **Temporal integrity verification:** every draw (`core.draw`, `core.keyed`, the `dist`
  functions) takes `at=`, the minute its value takes effect - metadata, values unchanged.
  `python -m planspiel.checks <scenario> --temporal [--strict]` replaces every draw effective after
  a cut and requires every earlier observation and decision to stay identical; it reports its
  coverage, and a world where nothing was replaced is "not tested", never "passed". A planted leak
  is found (the key check misses it); an honest forecast passes.

**Breaking:** the state of every scenario with a resource pool changes (booking ids, `until` on
every booking, pruning), so their state hashes change - the course of every reference world
(steps, actions, events, allocations, outcomes) was compared with 0.2.2 and is identical. The 0.2.2
reference hashes are in the repository's history (the file was removed in 0.5.5). Runs recorded with 0.2.2 are
replayed with 0.2.2 (the engine identity refuses others).

## 0.2.2 - 2026-12-11

Statistics validation - ADEMP 2, modules A-D (informative missingness; continuous and count outcomes;
studentized and wild cluster bootstrap; multiplicity):

- The protocol ([docs/validation/ademp2.md](https://github.com/leifmarkthaler/planspiel/blob/main/docs/validation/ademp2.md))
  committed before any code or run, with three amendments recorded before the final run; the benchmark
  (`python -m planspiel.validation --ademp2a`): seven missingness mechanisms, complete case against
  worst/best-case bounds, decisions fixed in advance; `stats.bounds_from_values` shared by production and
  the benchmark.
- Modules B, C and D (`--ademp2b`, `--ademp2c`, `--ademp2d`), each protocol committed before its code:
  continuous outcomes in four shapes and counts (Poisson, overdispersed, zero-inflated, rare); the
  studentized cluster bootstrap and the wild cluster bootstrap (Rademacher, Webb) as validation-only
  intervals; three contrasts against a reference under Bonferroni. ADEMP 1's analysis is shared (its
  results unchanged).
- Final results of all four modules archived in `docs/validation/`, with their prespecified decisions.
  No production default or warning changed; the changes the results suggest are listed as proposals
  in `docs/validation/README.md`.

Reports:

- **Educational report mode (opt-in)**: `--educational` on `planspiel.experiment` and
  `planspiel.validation`, and `python -m planspiel.report <result.json> [--educational]`, which renders a
  saved result again without running anything. Adds "How to interpret this report" - fixed, reviewed
  explanations chosen by what the result contains, each linked to the documentation, and for ADEMP 2
  module A a worked example taken from the result. Presentation only: numbers, warnings and decisions are
  identical in both modes.
- Every report (both modes) ends with the calculation's provenance and methodology references, linked at
  the revision the result was calculated with; a document or section that did not exist then is named,
  not linked as if it applied; a later renderer is stated. A saved ADEMP 2 result shows decision 4 in the
  version it was decided under.

README: a new opening - reproducible world simulation and counterfactual experiments.

Dataset export, after a review of 0.2.1:

- **`--truth changes` now records deletions**: a variable (or subject) that disappears from the hidden
  state gets a row of value_type `deleted`. 0.2.1 omitted them, so a change-only export could be
  rebuilt with values that no longer existed (no packaged scenario drops a variable - re-export
  change-only datasets of your own scenarios that do). Tested: every full snapshot is rebuilt exactly.
- Every source run's history is verified by Gleitzeit against its seal before export (fails closed;
  recorded in the manifest).
- Atomic publication: tables, digests and manifest are written to a staging folder and moved into
  place only when complete.
- A requested partition that receives no seed is reported (manifest and run result: `warnings`).
- A scenario can declare `SOURCE_MODULES` (helper modules it imports) - part of its source identity.
- README: the final ADEMP report linked, with its validated scope (binary outcomes) and what it
  does not cover.

## 0.2.1 - 2026-12-11

Dataset export corrected and hardened after a review of 0.2.0. **0.2.0's manifest could call
counterfactual coupling "established" for worlds that were not coupled** (it only asked whether the
scenario has an oracle) - re-export datasets made with 0.2.0.

- Coupling from evidence: the scenario's closed-form oracle runs on every exported world; only
  worlds that pass are coupled; a failure or an oracle that could not run says so; the experiment's
  E7 result is cited beside it. Without an oracle coupling stays "assumed".
- Verification compares every field replay regenerates - decision, clock, deciders, inputs and
  their hash, processed events, allocations, scenario hash and versions - besides the state,
  actions and observations; continuation runs must start where the run before ended; gaps in a
  run's steps are rejected; worlds must have ended, with a recorded final state (`allow_partial`
  for a labelled partial export); an empty export is an error. Proposed actions and invalid-action
  diagnostics are not compared (replay applies the applied actions by design).
- An external scenario module's source is identified, recorded with the experiment
  (`scenario_identity` in checks.json) and compared at export.
- Schema 2: values keep their type (`value_type`, exact `value_int`), JSON Pointer paths, empty
  containers kept, all four tables always created; deciders as decider, role, actor, subject;
  external inputs as their own phase (`after_input` - a new observer phase in `core.step`).
- Coverage stated in the manifest (from each world's first checkpoint; unverified first
  observations counted).
- Bounded memory: batches within a world (peak ~110 MB for 4 or 12 worlds of 99 patients, 281 MB
  unbatched); `--truth changes` (only changed values, 172 x fewer rows there); chunked file hashing
  and streamed downloads; a failed export leaves no files.
- Stable splits (default): a seed keeps its partition when seeds are added; `--split-mode exact`
  for exact counts; fractions validated.
- CI's live job exports a dataset from real Gleitzeit runs with continuations and a branch, checks
  it independently (`tests/live/check_dataset.py`) and requires a corrupted source to be refused.

## 0.2.0 - 2026-12-10

Planspiel becomes a layer over Gleitzeit with built-in scientific quality controls. Synthetic data
and placeholder clinical models only - nothing it produces is clinical evidence.

**Requires gleitzeit >= 0.5.6.**

### Breaking changes

- Planspiel's own archive, verification, replay viewer, provenance-graph export and checkpoint
  branching are removed: Gleitzeit runs, records, branches (`replay_workflow`), seals, archives and
  exports every world.
- Kernel: a decision that becomes due when the event queue runs empty is now taken - the world no
  longer ends with a decider pending. `triage_desk` worlds change (148 of 160 reference worlds; the
  last doctor's decision used to be lost); other scenarios are unchanged.
- Statistics: estimates and intervals are kept at full precision (the report rounds); new fields
  (estimand, inference, denominators, bounds, direction, zero_width, multiplicity); `favours` only
  from an interval that excludes 0, is not of zero width, from at least 10 seeds.
- Engine identity: a source digest of the package (independent of git) plus a separate execution
  environment; identities without evidence are never "the same engine".
- Experiments: stricter validation - branching agents among the experiment's agents, non-empty and
  unique seeds, depths, agents and axis values, colliding world ids, unsupported agent switches,
  `max_moments` within a Gleitzeit run (`gleitzeit_max_moments`), world-axis ranges.

### Experiments

- Batch experiments for any scenario (WORLD, METRICS, invariants from the scenario); originals,
  branches and full reruns continued past a run's loop limit alike, bounded, with progress checked.
- Checks: exact playback (engine, chain, recorded state), branch = full rerun (deterministic agents;
  model agents measured, not checked), exact reuse of decisions 1..k, original isolation, invariants
  at every decision and at the end (`invariants_always`, `invariants`), Gleitzeit verification, a
  scenario oracle (E7); a check without cases is "not executed" and fails the run.
- Incomplete worlds reported with their reason; one failing world never ends the experiment.

### Statistics

- Paired comparisons with explicit estimands (patient- or seed-weighted), one cluster bootstrap over
  seeds, sizing for the estimand reported, a prespecified primary family with Bonferroni intervals,
  worst/best-case bounds for flag outcomes, denominators, conditional time comparisons labelled,
  validated operating conditions stated in every report.
- BCa and cluster-robust t intervals (not default - the benchmark decided).

### Validation (docs/validation)

- A Monte Carlo benchmark of the statistics (`python -m planspiel.validation`) and the ADEMP
  benchmark (48 settings, 5,000 repetitions, protocol and amendment fixed before the final run).
- `causal_reference`: an analytical scenario with a closed-form oracle and negative controls,
  verified through Gleitzeit; an independent SimPy implementation from a written specification.
- Randomness audit per scenario (docs/random-streams.md).

### Scenarios

- Kernel: keyed random values, recorded external inputs and informants, shared resource pools,
  actors with roles, distributions, subjects beyond patients, declared action forms (ACTIONS) with
  a JSON Schema equal to the runtime check, a read-only observer in `core.step`.
- `long_term_monitoring`: an engine test of longitudinal care (placeholder numbers).
- Scenario checks: a state budget, run statistics, and a calibration report (`--calibrate`) that
  flags outcomes without contrast, free interventions and uninformative prevalence.
- Leakage measured with classifiers, fitted on training seeds, support counted in seeds.

### Datasets

- `planspiel.dataset`: recorded worlds exported as verified tables (observations, truth, events,
  outcomes) and a manifest, by a Gleitzeit run of its own; split by seed; Parquet with
  `planspiel[dataset]`, else JSON lines.

## 0.1.0.dev0 - 2026-12-09

First pre-release under the name Planspiel (formerly Gleitzeit Simulator).
