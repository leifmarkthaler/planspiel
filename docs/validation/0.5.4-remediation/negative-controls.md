# Negative controls (X3): `5df5f00` and the candidate, with each test's own message

*Names updated in 0.5.5: scenario and test names are written here as they are since 0.5.5, also inside quoted
output and commands. No number, date or finding was changed. A rerun against the sources of that time
needs the names found in those sources; the commands and the quoted output here show today's names, which those
sources did not print.*

The Group A and Group B regression tests run twice, each time with the candidate's test files:
- once against `5df5f00`'s source (`PYTHONPATH` set to a worktree of `5df5f00`, with the import path
  verified);
- once against the candidate.

Fresh environment: Python 3.11, `gleitzeit==0.5.8`, offline. Every test has its own row, and the message is
the first line of the failure pytest reported on `5df5f00` (GA-3). Commands: [README.md](README.md).

| | `5df5f00` | Candidate |
|---|---|---|
| Group A | {'fail': 385, 'pass': 373} | {'pass': 758} |
| Group B | {'fail': 35, 'pass': 7, 'error': 17} | {'pass': 59} |

**How to read the `5df5f00` column:**
- **pass:** a control for behaviour that must not change. It passes on `5df5f00` by design.
- **fail with an assertion or `DID NOT RAISE`:** the defect itself. A wrong trace, clock, end, outcome,
  classification, bound or hash, or input accepted that the contract refuses.
- **fail on a missing name (`KeyError`, `AttributeError`, `ImportError`), or not collected:** a test of
  something 0.5.4 adds, such as a label, a field, the supervisor or the bound function. Each such finding
  also has tests that fail on `5df5f00` for the defect itself:
  - **F10:** `test_one_unmatched_subject_in_one_arm_is_outside` and the other `outside` cases;
  - **F5:** `test_varying_a_parameter_a_declared_policy_reads_is_refused_without_the_acknowledgement`;
  - **F2:** `test_plan_bound.py`;
  - **F7, R4 and F3:** `test_start_lifecycle.py`. It goes through Studio's HTTP interface, which
    `5df5f00` had too, so on `5df5f00` it fails for the defects themselves:
    - a start in the same second fails with `FileExistsError` after its approval was used up;
    - a failed launch escapes and leaves no record;
    - a plan the page did not show is approved;
    - a snapshot is started under other code.

    Most `test_studio_execution.py` rows fail on `5df5f00` in its helper, which reads the approve form's
    plan digest (new in R4). Those rows are not negative controls; the substantive ones are in
    `test_start_lifecycle.py`.
  - **F6** (its interface did not exist on `5df5f00`): demonstrated with `5df5f00`'s own launcher in
    [f6_f7_demo_5df5f00.py](f6_f7_demo_5df5f00.py)
    ([its output](f6_f7_demo_5df5f00-output.txt)). A Studio that exits leaves the runner running past its
    limit, and the limit's outcome says "stopped after 2 s" while a Gleitzeit run it submitted is neither
    cancelled nor mentioned.

## Group A

| Finding | Test | On `5df5f00`: result and its own message | Candidate |
|---|---|---|---|
| F9 / GA-5 | `test_a_decider_due_at_the_horizon_is_not_asked_and_does_not_stop_the_other_events_at_h` | fail: AssertionError: assert [(90, 'ask'),..., 'ask_at_h')] == [(90, 'ask'),...100, 'after')] | pass |
| F9 / GA-5 | `test_a_decider_due_before_the_horizon_is_asked` | pass: - | pass |
| F9 / GA-5 | `test_a_first_arrival_after_the_horizon_changes_nothing` | fail: AssertionError: assert 'trace' not in {'schema_version': 1, 'scenario': {'version': 1}, 'seed': 1, 'clock': 150, ...} | pass |
| F9 / GA-5 | `test_a_same_time_cascade_beyond_the_limit_is_an_error_never_a_world` | fail: Failed: DID NOT RAISE Exception | pass |
| F9 / GA-5 | `test_a_step_never_handles_an_event_after_the_horizon` | fail: AssertionError: assert ([(90, 'ask'), (150, 'late')] == [(90, 'ask')] | pass |
| F9 / GA-5 | `test_a_terminal_event_does_not_stop_the_moment_at_once` | pass: - | pass |
| F9 / GA-5 | `test_a_terminal_event_then_queued_events` | fail: AssertionError: assert [(50, 'discha...), (120, 'y')] == [(50, 'discharge'), (60, 'x')] | pass |
| F9 / GA-5 | `test_an_action_committed_before_the_horizon_takes_effect_at_it_but_not_after` | fail: AssertionError: assert ([(90, 'ask'), (101, 'effect')] == [(90, 'ask')] | pass |
| F9 / GA-5 | `test_before_at_and_after_the_horizon` | fail: AssertionError: assert [(99, 'a'), (...), (101, 'c')] == [(99, 'a'), (100, 'b')] | pass |
| F9 / GA-5 | `test_events_created_at_the_horizon_are_processed` | fail: AssertionError: assert [(100, 'paren..., 'too_late')] == [(100, 'paren...100, 'child')] | pass |
| F9 / GA-5 | `test_finished_exactly_at_h_ends_at_the_horizon` | fail: AssertionError: assert ([(100, 'discharge')] == [(100, 'discharge')] | pass |
| F9 / GA-5 | `test_finished_with_an_event_after_h_queued_ends_at_the_horizon` | fail: AssertionError: assert [(50, 'discha...), (120, 'y')] == [(50, 'discharge')] | pass |
| F9 / GA-5 | `test_finished_with_nothing_left_ends_on_its_own_terms_at_its_own_time` | pass: - | pass |
| F9 / GA-5 | `test_replay_branch_and_full_rerun_end_alike` | fail: assert [20, 27, 45, 52, 80, 87, ...] == [20, 27, 45, 52, 80, 87, ...] | pass |
| F9 / GA-5 | `test_several_events_at_the_horizon_all_processed_in_queue_order` | fail: AssertionError: assert ((100, 'no more events') == (100, 'horizon') | pass |
| F9 / GA-5 | `test_the_time_outcome_is_censored_at_the_horizon` | fail: assert (130 == 100) | pass |
| F9 | `test_the_event_trace_at_h` | fail: AssertionError: assert [('arrive', 's6')] == [('arrive', '...check', 's6')] | pass |
| F9 | `test_the_hand_derived_table` | fail: AssertionError: s2 | pass |
| F9 | `test_an_ar1_trajectory_equals_its_hand_recursion_exactly` | fail: assert False | pass |
| F9 | `test_an_intervention_replaces_an_equation_in_its_window` | fail: assert (11 == 12) | pass |
| F9 | `test_conditions_rising_edge_once_and_refractory` | fail: assert (5, 480) == (6, 600) | pass |
| F9 | `test_illness_x_hashes_did_not_move` | fail: AssertionError: assert 'sha256:48f6d...8b14caf700d3a' == 'sha256:26665...239bb70679852' | pass |
| F9 | `test_the_worlds_end_as_recorded` | fail: AssertionError: 245 worlds end differently, e.g. ['long_term_monitoring\|w0\|minimal\|0', 'long_term_monitoring\|w0\|minimal\|10', 'long_term_monitoring\|w0\|minimal\|11', 'long_term_monitoring\ | pass |
| F10 / GA-2 | `test_a_conditional_time_outcome_is_outside_too` | fail: AssertionError: assert ('within' == 'outside' | pass |
| F10 / GA-2 | `test_a_count_metric_is_outside_too` | fail: AssertionError: assert ('within' == 'outside' | pass |
| F10 / GA-2 | `test_binary_bounds_count_the_unmatched_subject_and_agree_with_the_classification` | fail: AssertionError: assert ('within' == 'outside' | pass |
| F10 / GA-2 | `test_eligibility_never_increases_what_may_be_reported` | fail: KeyError: 'reasons' | pass |
| F10 / GA-2 | `test_execution_missingness_is_counted_in_worlds_and_is_outside` | fail: AssertionError: assert ('within' == 'outside' | pass |
| F10 / GA-2 | `test_one_unmatched_subject_in_one_arm_is_outside` | fail: AssertionError: assert 'within' == 'outside' | pass |
| F10 / GA-2 | `test_outcome_missingness_alone_keeps_the_existing_rules` | pass: - | pass |
| F10 / GA-2 | `test_the_fully_matched_control_is_within` | pass: - | pass |
| F10 / GA-2 | `test_the_three_labels_are_reported_in_their_own_units` | fail: KeyError: 'missingness' | pass |
| F10 / GA-2 | `test_unmatched_subjects_in_both_arms` | fail: AssertionError: assert ('within' == 'outside' | pass |
| F5 | `test_an_acknowledgement_without_variation_is_refused` | fail: Failed: DID NOT RAISE ValidationError | pass |
| F5 | `test_the_acknowledgement_is_not_a_general_bypass[given0-not a parameter of the model]` | fail: Failed: DID NOT RAISE ValidationError | pass |
| F5 | `test_the_acknowledgement_is_not_a_general_bypass[given1-not both varied here and read by a declared policy]` | fail: Failed: DID NOT RAISE ValidationError | pass |
| F5 | `test_the_acknowledgement_is_not_a_general_bypass[given2-more than once]` | fail: Failed: DID NOT RAISE ValidationError | pass |
| F5 | `test_the_acknowledgement_is_recorded_with_the_run` | fail: ImportError: cannot import name 'recorded_variation' from 'planspiel.experiment' (<base-5df5f00>/src/planspiel/experiment. | pass |
| F5 | `test_the_threshold_by_hand` | pass: - | pass |
| F5 | `test_varying_a_parameter_a_declared_policy_reads_is_refused_without_the_acknowledgement` | fail: Failed: DID NOT RAISE ValidationError | pass |
| F5 | `test_varying_a_parameter_no_declared_policy_reads_needs_no_acknowledgement` | pass: - | pass |
| F5 | `test_with_the_acknowledgement_it_runs_the_policy_at_the_default_and_the_world_at_the_override` | fail: AttributeError: 'Experiment' object has no attribute 'fixed_policy_parameters' | pass |
| F8 | `test_a_number_written_beyond_the_bound_is_refused_when_the_model_is_built[(1e20 if x > 0 else 0) > 5]` | fail: Failed: DID NOT RAISE any of (ExprError, ModelError, ValueError) | pass |
| F8 | `test_a_number_written_beyond_the_bound_is_refused_when_the_model_is_built[min(1e20, x)]` | fail: Failed: DID NOT RAISE any of (ExprError, ModelError, ValueError) | pass |
| F8 | `test_a_number_written_beyond_the_bound_is_refused_when_the_model_is_built[x < 1e20]` | fail: Failed: DID NOT RAISE any of (ExprError, ModelError, ValueError) | pass |
| F8 | `test_a_number_written_beyond_the_bound_is_refused_when_the_model_is_built[x < 1e999]` | fail: Failed: DID NOT RAISE any of (ExprError, ModelError, ValueError) | pass |
| F8 | `test_a_parameter_default_beyond_the_bound_is_refused[-inf]` | fail: Failed: DID NOT RAISE any of (ExprError, ModelError, ValueError) | pass |
| F8 | `test_a_parameter_default_beyond_the_bound_is_refused[1e+20]` | fail: Failed: DID NOT RAISE any of (ExprError, ModelError, ValueError) | pass |
| F8 | `test_a_parameter_default_beyond_the_bound_is_refused[inf]` | fail: Failed: DID NOT RAISE any of (ExprError, ModelError, ValueError) | pass |
| F8 | `test_a_parameter_default_beyond_the_bound_is_refused[nan]` | fail: Failed: DID NOT RAISE any of (ExprError, ModelError, ValueError) | pass |
| F8 | `test_a_unary_result_and_a_node_function_result_are_checked` | fail: Failed: DID NOT RAISE ExprError | pass |
| F8 | `test_a_world_override_beyond_the_bound_is_refused[1e+20]` | fail: Failed: DID NOT RAISE any of (ExprError, ModelError, ValueError) | pass |
| F8 | `test_a_world_override_beyond_the_bound_is_refused[inf]` | fail: Failed: DID NOT RAISE any of (ExprError, ModelError, ValueError) | pass |
| F8 | `test_a_world_override_beyond_the_bound_is_refused[nan]` | fail: Failed: DID NOT RAISE any of (ExprError, ModelError, ValueError) | pass |
| F8 | `test_at_run_time_every_value_read_by_name_is_checked` | fail: Failed: DID NOT RAISE ExprError | pass |
| F8 | `test_the_bound_itself_missing_values_and_booleans_are_unchanged` | pass: - | pass |
| F8 | `test_valid_trajectories_are_unchanged` | pass: - | pass |
| F9 | `test_the_closed_forms` (701 arrival minutes) | 337 fail, 364 pass (minutes far from H, where both contracts agree). E.g. assert (True, True, False, 2, 60) == (False, False...e, None (x100); assert (True, True, True, 4, 240) == (True, True, False, 4,  (x59); assert (True, True, False, 4, 180 | 701/701 pass |

## Group B

| Finding | Test | On `5df5f00`: result and its own message | Candidate |
|---|---|---|---|
| F1 | `test_a_full_run_keeps_its_continuations` | pass: - | pass |
| F1 | `test_a_preview_draws_no_inference` | fail: ImportError: cannot import name 'analysis_of' from 'planspiel.experiment' (<base-5df5f00>/src/planspiel/experiment.py) | pass |
| F1 | `test_a_preview_world_gets_exactly_one_run_whatever_max_runs_was[given0]` | fail: AttributeError: 'Experiment' object has no attribute 'preview' | pass |
| F1 | `test_a_preview_world_gets_exactly_one_run_whatever_max_runs_was[given1]` | fail: AttributeError: 'Experiment' object has no attribute 'preview' | pass |
| F1 | `test_a_preview_world_gets_exactly_one_run_whatever_max_runs_was[given2]` | fail: AttributeError: 'Experiment' object has no attribute 'preview' | pass |
| F1 | `test_a_preview_world_that_ends_in_its_run_is_complete_not_truncated` | fail: KeyError: 'truncated' | pass |
| F1 | `test_the_approval_plan_shows_agents_subjects_and_parameter_combinations` | fail: KeyError: 'preview' | pass |
| F1 | `test_the_preview_limit_is_30_moments_even_when_the_experiment_asks_more` | fail: AssertionError: assert (30 == 30 and 20 == 1) | pass |
| F1 | `test_the_runner_refuses_a_preview_beyond_its_limits[extra0-exactly one Gleitzeit run]` | fail: Failed: DID NOT RAISE ValidationError | pass |
| F1 | `test_the_runner_refuses_a_preview_beyond_its_limits[extra1-at most 2 seeds]` | fail: Failed: DID NOT RAISE ValidationError | pass |
| F1 | `test_the_runner_refuses_a_preview_beyond_its_limits[extra2-at most 30 moments]` | fail: Failed: DID NOT RAISE ValidationError | pass |
| F1 | `test_the_runner_refuses_a_preview_beyond_its_limits[extra3-no branching]` | fail: Failed: DID NOT RAISE ValidationError | pass |
| F2 | `test_continuations_are_counted` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F2 | `test_model_agents_make_provider_requests_and_roles_count` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F2 | `test_studio_shows_the_bound_and_says_it_is_intended_execution` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F2 | `test_the_zero_model_call_control` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F2 | `test_what_runs_never_exceeds_the_bound[branches, convergence included]` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F2 | `test_what_runs_never_exceeds_the_bound[interventions]` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F2 | `test_what_runs_never_exceeds_the_bound[originals with continuations]` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F2 | `test_what_runs_never_exceeds_the_bound[several patients]` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F2 | `test_studios_plan_is_not_below_what_the_runner_may_do` | fail: assert 100 >= (3 * 600) | pass |
| F7 / R4 / F3 | `test_a_launch_that_fails_after_the_approval_is_used_is_recorded` | fail: AssertionError: raised OSError: fork failed | pass |
| F7 / R4 / F3 | `test_a_start_is_refused_when_the_code_changed_after_the_snapshot` | fail: AssertionError: started a snapshot under other code | pass |
| F7 / R4 / F3 | `test_an_approval_is_refused_when_the_plan_is_no_longer_the_one_shown` | fail: AssertionError: approved a plan the page did not show | pass |
| F7 / R4 / F3 | `test_one_approval_starts_once` | pass: - | pass |
| F7 / R4 / F3 | `test_two_approvals_started_in_the_same_second_both_start` | fail: AssertionError: raised FileExistsError: [Errno 17] File exists: '/private/var/folders/8q/cl97vxp555vgf64l0ln7zp700000gn/T/pytest-of-leifmarkthaler/pytest-1675/test_two_ap | pass |
| F6 / F7 | `test_a_completed_runner` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F6 / F7 | `test_a_runner_that_cannot_be_started_is_a_recorded_launch_error` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F6 / F7 | `test_a_runner_that_ends_at_once_is_recorded_with_its_reason` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F6 / F7 | `test_a_submission_without_a_run_id_has_an_unknown_outcome` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F6 / F7 | `test_after_a_restart_a_silent_supervisor_is_unknown_never_running` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F6 / F7 | `test_an_already_completed_remote_run_is_confirmed_without_a_cancel` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F6 / F7 | `test_at_the_limit_an_active_remote_run_is_cancelled_and_confirmed` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F6 / F7 | `test_network_loss_leaves_the_runs_unresolved_never_stopped` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| F6 / F7 | `test_the_limit_holds_when_studio_is_gone` | error: not collected on 5df5f00: the module imports what 5df5f00 lacks | pass |
| Studio (R4, F3, F7) | `test_a_change_between_approval_and_start_refuses_the_start` | fail: AttributeError: 'NoneType' object has no attribute 'group' | pass |
| Studio (R4, F3, F7) | `test_a_changed_draft_is_a_new_snapshot_the_same_draft_the_same` | pass: - | pass |
| Studio (R4, F3, F7) | `test_a_changed_snapshot_is_refused` | fail: AttributeError: 'NoneType' object has no attribute 'group' | pass |
| Studio (R4, F3, F7) | `test_a_preparation_error_is_recorded_and_leaves_the_approval_unused` | fail: AttributeError: 'NoneType' object has no attribute 'group' | pass |
| Studio (R4, F3, F7) | `test_a_preview_is_a_bounded_gleitzeit_run_approved_like_a_run` | fail: AttributeError: 'NoneType' object has no attribute 'group' | pass |
| Studio (R4, F3, F7) | `test_a_restarted_studio_reads_the_execution_again` | fail: ImportError: cannot import name 'lifecycle' from 'planspiel.studio' (<base-5df5f00>/src/planspiel/studio/__init__.py) | pass |
| Studio (R4, F3, F7) | `test_a_run_goes_from_snapshot_through_approval_to_gleitzeit` | fail: AttributeError: 'NoneType' object has no attribute 'group' | pass |
| Studio (R4, F3, F7) | `test_a_snapshot_from_before_the_horizon_contract_needs_a_new_snapshot` | fail: ImportError: cannot import name 'frozen_differences' from 'planspiel.identity' (<base-5df5f00>/src/planspiel/identity.py) | pass |
| Studio (R4, F3, F7) | `test_a_snapshot_hash_is_an_input_of_the_first_task_in_gleitzeit` | pass: - | pass |
| Studio (R4, F3, F7) | `test_a_snapshot_of_other_code_cannot_be_approved` | fail: AttributeError: module 'planspiel.identity' has no attribute 'frozen_identity' | pass |
| Studio (R4, F3, F7) | `test_a_supervisor_that_cannot_be_started_is_recorded_and_not_retried` | fail: AttributeError: 'NoneType' object has no attribute 'group' | pass |
| Studio (R4, F3, F7) | `test_an_approval_binds_the_plan_the_page_showed` | fail: AttributeError: 'NoneType' object has no attribute 'group' | pass |
| Studio (R4, F3, F7) | `test_an_approval_starts_once` | fail: AttributeError: 'NoneType' object has no attribute 'group' | pass |
| Studio (R4, F3, F7) | `test_invalid_drafts_and_experiments_get_no_snapshot` | pass: - | pass |
| Studio (R4, F3, F7) | `test_nothing_in_run_experiment_rebinds_the_snapshot_parameter` | pass: - | pass |
| Studio (R4, F3, F7) | `test_simultaneous_distinct_approvals_get_distinct_executions` | fail: AttributeError: 'NoneType' object has no attribute 'group' | pass |
| Studio (R4, F3, F7) | `test_starting_and_approving_are_posts_with_studios_csrf` | fail: AttributeError: 'NoneType' object has no attribute 'group' | pass |
| Studio (R4, F3, F7) | `test_the_approved_plan_must_still_be_the_plan` | fail: AttributeError: 'NoneType' object has no attribute 'group' | pass |
| Studio (R4, F3, F7) | `test_the_runner_carries_the_snapshot_into_every_worlds_first_run` | fail: AttributeError: <module 'planspiel.branch' from '<base-5df5f00>/src/planspiel/branch.py'> has no attribute 'submit_and_col | pass |
| Studio (R4, F3, F7) | `test_the_runner_refuses_before_it_submits_anything` | fail: AttributeError: module 'planspiel.studio.execution' has no attribute 'frozen_for_the_runner' | pass |
| Studio (R4, F3, F7) | `test_the_supervisor_is_started_apart_from_studio_at_the_configured_address` | fail: AttributeError: module 'planspiel.studio.execution' has no attribute 'launch_supervisor' | pass |
| Studio (R4, F3, F7) | `test_the_token_stays_out_of_everything_studio_writes_and_sends` | fail: AttributeError: 'NoneType' object has no attribute 'group' | pass |
| Studio (R4, F3, F7) | `test_two_starts_at_once_use_one_approval_once` | pass: - | pass |
| Studio (R4, F3, F7) | `test_unchanged_code_runs_and_the_runner_gets_the_frozen_identity` | fail: AttributeError: 'NoneType' object has no attribute 'group' | pass |

## GA-2 and GA-5 against `4e21108`

GA-2's defect was introduced in Group A, so its test is run against `4e21108`, Group A's candidate. GA-5
changed no behaviour (it states the order of ends), so its tests pass on `4e21108` too.

| Test | On `4e21108` | Candidate |
|---|---|---|
| `test_a_terminal_event_does_not_stop_the_moment_at_once` | pass: - | pass |
| `test_finished_exactly_at_h_ends_at_the_horizon` | pass: - | pass |
| `test_finished_with_an_event_after_h_queued_ends_at_the_horizon` | pass: - | pass |
| `test_finished_with_nothing_left_ends_on_its_own_terms_at_its_own_time` | pass: - | pass |
| `test_eligibility_never_increases_what_may_be_reported` | fail: AssertionError: assert ('outside' == 'inadequate' | pass |


## Group C

| Finding | Test | On `5df5f00`: result and its own message | Candidate |
|---|---|---|---|
| F4 | `test_an_interrupted_save_leaves_the_old_or_the_new_revision_never_a_mix[1]` | pass: - | pass |
| F4 | `test_an_interrupted_save_leaves_the_old_or_the_new_revision_never_a_mix[2]` | fail: AssertionError: {'source': 'S4', 'experiment': 'E3', 'title': 'T3', 'revision': 3} | pass |
| F4 | `test_an_interrupted_save_leaves_the_old_or_the_new_revision_never_a_mix[3]` | fail: AssertionError: {'source': 'S4', 'experiment': 'E4', 'title': 'T3', 'revision': 3} | pass |
| F4 | `test_every_publication_step[file:source.py]` | fail: Failed: DID NOT RAISE Interrupted | pass |
| F4 | `test_every_publication_step[file:experiment.yaml]` | fail: Failed: DID NOT RAISE Interrupted | pass |
| F4 | `test_every_publication_step[file:meta.json]` | fail: Failed: DID NOT RAISE Interrupted | pass |
| F4 | `test_every_publication_step[revision-renamed]` | fail: Failed: DID NOT RAISE Interrupted | pass |
| F4 | `test_every_publication_step[published]` | fail: Failed: DID NOT RAISE Interrupted | pass |
| F4 | `test_a_reader_during_saves_always_sees_one_revision` | fail: AssertionError: [{'source': 'S4', 'experiment': 'E3', 'title': 'T3', 'revision': 3}, {'source': 'S4', 'experiment': 'E3', 'title': 'T3', 'revision': 3}, {'source': 'S4',  | pass |
| F4 | `test_a_metadata_only_edit_is_a_new_revision_with_the_same_inputs` | pass: - | pass |
| F4 | `test_invalid_source_has_no_model_and_a_stale_save_is_a_conflict` | pass: - | pass |
| F4 | `test_a_draft_from_before_the_revision_folders_is_read_and_migrated` | fail: AssertionError: assert (False) | pass |
| F4 | `test_the_saved_model_must_correspond_to_the_saved_source_before_freezing` | fail: AssertionError: assert ('HX-Redirect' not in Headers({'hx-redirect': '/snapshots/sha256:edda0402c31aafff6e79d21ef9f5e0f783e9efeb21cac3cabf1cbc9237966e50', 'content-length | pass |
| R2 | `test_a_failed_submission_is_an_unknown_outcome_never_sent_again[error0]` | fail: AssertionError: error: TimeoutError: the answer did not come | pass |
| R2 | `test_a_failed_submission_is_an_unknown_outcome_never_sent_again[error1]` | fail: AssertionError: error: ConnectionResetError: connection reset after sending | pass |
| R2 | `test_a_failed_submission_is_an_unknown_outcome_never_sent_again[error2]` | fail: AssertionError: error: OutcomeUnknownError: sent; Gleitzeit cannot say whether it was created | pass |
| R2 | `test_the_record_keeps_it_unknown` | fail: ImportError: cannot import name 'remote' from 'planspiel.studio' (<base-5df5f00>/src/planspiel/studio/__init__.py) | pass |
| R3 | `test_the_gleitzeit_floor_is_the_tested_version` | fail: assert None | pass |

The three `pass` rows on `5df5f00` are controls: a metadata-only edit, a stale save as a conflict, and the
first write of an interrupted save (before anything of the new revision is written). Every other row fails
on `5df5f00` for the defect itself:
- an interrupted save left the new source with the old metadata;
- a reader during saves saw mixed revisions;
- a model that does not correspond to its source was frozen;
- a failed submission was reported as a bare error;
- the floor was `gleitzeit>=0.5.6`.

## The Group B review's items (GB-1 to GB-4) against `999bf1e`

GB-1 to GB-4 corrected `999bf1e` (Group B's candidate), so their tests are run against it.
- **The earlier F6/F7 tests** (the first eight rows) pass on `999bf1e` too, as they should.
- **GB-4** asks for verification, not a change. Its death-after-sending test passes on `999bf1e`, which
  confirms that the intent was durable there already. Its partial-line test fails only on the `collected`
  key, which `999bf1e` did not record yet.
- **GB-2's test** fails on a missing name (`RESOLVE_TOTAL_S`). Its substantive counterpart is the
  reproduction below.

| Test | On `999bf1e`: result and its own message |
|---|---|
| `test_at_the_limit_an_active_remote_run_is_cancelled_and_confirmed` | pass: - |
| `test_an_already_completed_remote_run_is_confirmed_without_a_cancel` | pass: - |
| `test_network_loss_leaves_the_runs_unresolved_never_stopped` | pass: - |
| `test_a_submission_without_a_run_id_has_an_unknown_outcome` | pass: - |
| `test_the_limit_holds_when_studio_is_gone` | pass: - |
| `test_a_runner_that_ends_at_once_is_recorded_with_its_reason` | pass: - |
| `test_a_runner_that_cannot_be_started_is_a_recorded_launch_error` | pass: - |
| `test_a_completed_runner` | pass: - |
| `test_after_a_restart_a_silent_supervisor_is_unknown_never_running` | fail: AssertionError: assert 'unknown' == 'interrupted' |
| `test_a_failed_runner_with_an_open_run_and_a_submission_without_an_id` | fail: KeyError: 'remote' |
| `test_a_failed_preview_cancels_its_open_runs` | fail: AssertionError: assert ('failed' == 'failed' |
| `test_a_runner_that_exits_0_after_a_collection_timeout_discloses_the_run` | fail: AssertionError: assert ('completed' == 'completed' |
| `test_a_clean_success_needs_no_question` | fail: KeyError: 'remote' |
| `test_a_resolution_longer_than_the_stale_limit_is_never_shown_unknown` | fail: AttributeError: <module 'planspiel.studio.supervise' from '<base-999bf1e>/src/planspiel/studio/supervise.py'> has no attri |
| `test_a_death_after_sending_leaves_the_submission_unknown` | pass: - |
| `test_a_partly_written_line_never_erases_an_obligation` | fail: KeyError: 'collected' |
| `test_the_final_statuses_are_gleitzeits_own` | fail: AssertionError: assert ({'cancelled',...d', 'timeout'} == {'cancelled',...gs', 'failed'} |
| `test_an_interrupted_start_says_what_the_approval_store_knows` | fail: assert 0 == 2 |

The reproductions of the defects, run unchanged against the candidate:
- [gb1-failed_runner_demo-on-candidate.txt](gb1-failed_runner_demo-on-candidate.txt): the failed runner's
  record now accounts for its open run and its submission without an id. On `999bf1e`: `failed`, no
  `remote`, never asked.
- [gb2-heartbeat_gap_demo-on-candidate.txt](gb2-heartbeat_gap_demo-on-candidate.txt): during a 60 s
  resolution Studio shows `resolving`, never `unknown`. On `999bf1e`: `unknown` from second 31 to 63.
