# Two small examples

Two packaged scenarios, small enough to check by hand: a queue where the order matters, and a decision where
information can be bought. Both are illustrative - invented numbers, examples of the engine, not of any real system.
Their labels (two-job queue, information acquisition) are presentation only; the modules, fields and policy ids are
what the code and the records use.

## The two-job queue (`two_job_queue`)

| | |
|---|---|
| Decision | which waiting job the free server takes first, when both wait at once: `{"serve": "j1"\|"j2"}` |
| Information | both jobs' service minutes, weights and waits, and the time - nothing is hidden |
| Without contention | a lone waiting job is served at once, without a decision |
| An answer that cannot be applied | j1 is served first, then j2; the answer is recorded as invalid; nobody is asked again |
| Cost | each job's `cost` is its weight times the minute its service ends; a world's total is the sum over both jobs; lower is better |
| Horizon | 4 hours - within the declared world ranges (service at most 120 minutes each, j2 arriving by minute 60) both jobs finish by then |
| Policies | `first_come`, `shortest_first`, `weighted_shortest_first` |

With the defaults (j1: 30 minutes, weight 1; j2: 10 minutes, weight 3), serving j1 first ends j1 at 30 and j2 at 40,
cost 30 + 120 = 150; serving j2 first ends j2 at 10 and j1 at 40, cost 30 + 40 = 70. So `shortest_first` minus
`first_come` is -80 for the world's total, or -40 per job.

**Totals and means per job.** An experiment's summary reports `cost` as a mean over jobs, paired by world - half the
world's total here, since every world has two jobs. `experiments/two-job-queue.yaml` varies four configurations
(`j1_minutes` 30 or 20, `j1_weight` 1 or 4) at one seed: there `shortest_first` minus `first_come` is -25 per job on
average (-50 in mean total), a worked comparison over four fixed worlds, descriptive only - with one seed there is
no sampling variation to estimate. Check it without Gleitzeit:

```python
from planspiel import core
from planspiel.scenarios import load, policies, subjects

queue = load("two_job_queue")
for name, cost in (("first_come", 150), ("shortest_first", 70)):
    pol = policies(queue, "dispatcher")[name]
    final, records = core.run(queue.initial_state(0), {"dispatcher": pol}, queue)
    total = sum(queue.outcome(final, j)["cost"] for j in subjects(queue, final))
    assert total == cost and len(records) == 1
    print(name, "order", [a["patient"] for a in records[0]["allocations"]], "cost", total)
```

## Information at a cost (`information_acquisition`)

| | |
|---|---|
| Decision | per subject: `{"choice": "test"\|"treat"\|"release"}` - asked at minute 0, and again when Test 1's result arrives |
| Information | the prevalence of Factor A, the costs, and Test 1's status (`not done`, `pending`, `positive`, `negative`) - Factor A itself is hidden |
| Actions and costs | Test 1: 1, its result 30 minutes later, revealing Factor A exactly (a second Test 1 is refused, not charged); treat: 3; release: 10 if Factor A is present, else 0 |
| An answer that cannot be applied | an answer outside the form, or a second Test 1 for the same subject (refused by the scenario, not charged), is recorded as invalid and the subject is asked again 10 minutes later - if that is still before the horizon; nobody is asked at the horizon itself |
| Horizon | 2 hours - an undecided subject counts as released (10 if Factor A is present). A Test 1 bought at or after minute 90 still costs 1, but its result arrives at or after the horizon, so no decision follows: with Factor A present such a subject costs 11 |
| Policies | `treat_all`, `release_all`, `test_then_act` |

With prevalence 0.3, treating everyone costs 3 per subject, releasing everyone 3 on average, and testing first 1.9 on
average (1, plus 3 for the 30 % who carry Factor A). Per subject, testing first costs 4 if Factor A is present and 1
if not - 1 more than acting right with the truth known (3 or 0), but 1 + 3p on average before it is known, below both
unconditional choices (3 and 10p) for prevalences between 1/7 and 2/3. After a refused second Test 1 (its result came
at minute 30) the next decision is at minute 40; after an answer that cannot be applied at minute 0, at minute 10.
Check it without Gleitzeit:

```python
from planspiel import core
from planspiel.scenarios import load, policies, subjects

info = load("information_acquisition")
for name in ("treat_all", "release_all", "test_then_act"):
    pol = policies(info, "decider")[name]
    final, records = core.run(info.initial_state(1, subjects=20), {"decider": pol}, info)
    costs = [info.outcome(final, s)["cost"] for s in subjects(info, final)]
    print(name, "mean cost", sum(costs) / len(costs))
    if name == "test_then_act":
        assert all(info.outcome(final, s)["cost"] == (4 if info.outcome(final, s)["factor_a"] else 1)
                   for s in subjects(info, final))
```

## Running them in Gleitzeit

Both run like every scenario - one Gleitzeit run per world, continued in further runs when a world is longer than a
run holds (its capacity is computed per run; the documented defaults fit in one run). Scripted or with a model agent
(selectors as in [cli.md](cli.md)):

    python -m planspiel.workflow --scenario two_job_queue --agent shortest_first --world '{}'
    python -m planspiel.workflow --scenario information_acquisition --agent test_then_act --world '{"subjects": 3}'
    python -m planspiel.experiment experiments/two-job-queue.yaml
    python -m planspiel.experiment experiments/information-acquisition.yaml

**For a result that is published.** An experiment's own evidence check (E6) is shallow by default: it verifies the
records' digests. A publication-grade result also asks for both of these, after the run:

    python -m planspiel.verify experiments/two-job-queue.yaml --submissions <submissions> --manifests <manifests>
    python -m planspiel.dataset export <the experiment's output folder> --deep

The first reads the runs back offline against the plan and the runner's submission record, with Gleitzeit's
decision check on every run. The second verifies every source run's evidence deep - every value and file behind
its digests re-hashed. The same holds for `experiments/information-acquisition.yaml`. There is no publication
mode in 0.5.5 that requires them; the two experiment files name them.

A model agent (`--agent ollama:<model>` or `openai:<alias>/<model>`) receives each scenario's prompt with the declared
answer form; its answer is checked against the form, and an answer that cannot be applied is recorded and handled as
described in each table above. Nothing here says how well a particular model chooses.

**Recorded wording.** Both examples keep the kernel's general record fields: an allocation names the job in a field
called `patient`, and a world whose subjects have all finished before the horizon records the end reason
`all patients discharged` - the kernel's wording, kept as recorded (the command line prints it as it is). A world that
reaches the horizon records `horizon` instead, even when every subject finishes exactly then: with both service times
at 120 minutes, both jobs complete by minute 240 and the end reason is `horizon`. They mean the jobs or subjects here.

`python -m planspiel.checks two_job_queue` and `python -m planspiel.checks information_acquisition` run the scenario
checks (determinism, playback, no leak of hidden state, ends).
