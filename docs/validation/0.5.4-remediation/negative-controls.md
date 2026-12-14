# Negative controls (X3): Group A on `5df5f00` and on the candidate

Every Group A regression test was run twice with the candidate's test files: once against `5df5f00`'s
source (`PYTHONPATH` set to a worktree of `5df5f00`, with the import path verified), and once against the
candidate. Fresh environment: Python 3.11, `gleitzeit==0.5.8`, offline.

- **Candidate** (`c274a38`, Group A's last code commit): **753 passed, 0 failed.**
- **`5df5f00`: 382 failed, 371 passed.** Of the passes:
  - 364 are arrival minutes of the closed-form reference far enough from the horizon that contract 1 and
    contract 2 agree;
  - the other 7 are controls for behaviour that must not change, and pass by design.

## How each failure on `5df5f00` fails

Every failure on `5df5f00` is substantive except three:
- a trace, clock, end, outcome, classification or hash that differs from the oracle;
- or input accepted where the contract refuses it ("DID NOT RAISE").

The three exceptions fail on a missing name because they test new features themselves: the F10 labels, and
F5's acknowledgement field and its recording. Their defect-side counterparts fail substantively: "within"
instead of "outside", and a varied parameter read by a policy accepted without acknowledgement.

| Finding | Test | Cases | `5df5f00` pass / fail | Candidate pass / fail | Failure on `5df5f00` |
|---|---|---|---|---|---|
| F9 | `test_horizon_contract::test_before_at_and_after_the_horizon` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F9 | `test_horizon_contract::test_several_events_at_the_horizon_all_processed_in_queue_order` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F9 | `test_horizon_contract::test_events_created_at_the_horizon_are_processed` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F9 | `test_horizon_contract::test_a_first_arrival_after_the_horizon_changes_nothing` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F9 | `test_horizon_contract::test_a_terminal_event_then_queued_events` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F9 | `test_horizon_contract::test_the_time_outcome_is_censored_at_the_horizon` | 1 | 0 / 1 | 1 / 0 | assertion: assert (130 == 100) |
| F9 | `test_horizon_contract::test_a_decider_due_before_the_horizon_is_asked` | 1 | 1 / 0 | 1 / 0 | passes - a control (unchanged behaviour) |
| F9 | `test_horizon_contract::test_a_decider_due_at_the_horizon_is_not_asked_and_does_not_stop_the_other_events_at_h` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F9 | `test_horizon_contract::test_an_action_committed_before_the_horizon_takes_effect_at_it_but_not_after` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F9 | `test_horizon_contract::test_a_step_never_handles_an_event_after_the_horizon` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F9 | `test_horizon_contract::test_replay_branch_and_full_rerun_end_alike` | 1 | 0 / 1 | 1 / 0 | assertion: assert [20, 27, 45, 52, 80, 87, ...] == [20, 27, 45, 52, 80, |
| F9 | `test_horizon_contract::test_a_same_time_cascade_beyond_the_limit_is_an_error_never_a_world` | 1 | 0 / 1 | 1 / 0 | accepted where the contract refuses |
| F9 | `test_horizon_reference::test_the_hand_derived_table` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F9 | `test_horizon_reference::test_the_event_trace_at_h` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F9 | `test_horizon_reference::test_the_closed_forms` | 701 | 364 / 337 | 701 / 0 | the outcome tuple differs (asked, left, checks, censored time; arrivals after H counted as arrived) |
| F10 | `test_unmatched_subjects::test_the_fully_matched_control_is_within` | 1 | 1 / 0 | 1 / 0 | passes - a control (unchanged behaviour) |
| F10 | `test_unmatched_subjects::test_the_three_labels_are_reported_in_their_own_units` | 1 | 0 / 1 | 1 / 0 | missing name (KeyError): a test of the new feature itself |
| F10 | `test_unmatched_subjects::test_one_unmatched_subject_in_one_arm_is_outside` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F10 | `test_unmatched_subjects::test_unmatched_subjects_in_both_arms` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F10 | `test_unmatched_subjects::test_execution_missingness_is_counted_in_worlds_and_is_outside` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F10 | `test_unmatched_subjects::test_outcome_missingness_alone_keeps_the_existing_rules` | 1 | 1 / 0 | 1 / 0 | passes - a control (unchanged behaviour) |
| F10 | `test_unmatched_subjects::test_a_count_metric_is_outside_too` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F10 | `test_unmatched_subjects::test_a_conditional_time_outcome_is_outside_too` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F10 | `test_unmatched_subjects::test_binary_bounds_count_the_unmatched_subject_and_agree_with_the_classification` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F5 | `test_policy_parameters::test_varying_a_parameter_a_declared_policy_reads_is_refused_without_the_acknowledgement` | 1 | 0 / 1 | 1 / 0 | accepted where the contract refuses |
| F5 | `test_policy_parameters::test_with_the_acknowledgement_it_runs_the_policy_at_the_default_and_the_world_at_the_override` | 1 | 0 / 1 | 1 / 0 | missing name (AttributeError): a test of the new feature itself |
| F5 | `test_policy_parameters::test_the_acknowledgement_is_recorded_with_the_run` | 1 | 0 / 1 | 1 / 0 | missing name (ImportError): a test of the new feature itself |
| F5 | `test_policy_parameters::test_the_acknowledgement_is_not_a_general_bypass` | 3 | 0 / 3 | 3 / 0 | accepted where the contract refuses |
| F5 | `test_policy_parameters::test_an_acknowledgement_without_variation_is_refused` | 1 | 0 / 1 | 1 / 0 | accepted where the contract refuses |
| F5 | `test_policy_parameters::test_varying_a_parameter_no_declared_policy_reads_needs_no_acknowledgement` | 1 | 1 / 0 | 1 / 0 | passes - a control (unchanged behaviour) |
| F5 | `test_policy_parameters::test_the_threshold_by_hand` | 1 | 1 / 0 | 1 / 0 | passes - a control (unchanged behaviour) |
| F8 | `test_numeric_invariant::test_a_number_written_beyond_the_bound_is_refused_when_the_model_is_built` | 4 | 0 / 4 | 4 / 0 | accepted where the contract refuses |
| F8 | `test_numeric_invariant::test_a_parameter_default_beyond_the_bound_is_refused` | 4 | 0 / 4 | 4 / 0 | accepted where the contract refuses |
| F8 | `test_numeric_invariant::test_a_world_override_beyond_the_bound_is_refused` | 3 | 0 / 3 | 3 / 0 | accepted where the contract refuses |
| F8 | `test_numeric_invariant::test_at_run_time_every_value_read_by_name_is_checked` | 1 | 0 / 1 | 1 / 0 | accepted where the contract refuses |
| F8 | `test_numeric_invariant::test_a_unary_result_and_a_node_function_result_are_checked` | 1 | 0 / 1 | 1 / 0 | accepted where the contract refuses |
| F8 | `test_numeric_invariant::test_the_bound_itself_missing_values_and_booleans_are_unchanged` | 1 | 1 / 0 | 1 / 0 | passes - a control (unchanged behaviour) |
| F8 | `test_numeric_invariant::test_valid_trajectories_are_unchanged` | 1 | 1 / 0 | 1 / 0 | passes - a control (unchanged behaviour) |
| F9 | `test_model_references::test_an_ar1_trajectory_equals_its_hand_recursion_exactly` | 1 | 0 / 1 | 1 / 0 | assertion: assert False |
| F9 | `test_model_semantics::test_conditions_rising_edge_once_and_refractory` | 1 | 0 / 1 | 1 / 0 | assertion: assert (5, 480) == (6, 600) |
| F9 | `test_model_semantics::test_an_intervention_replaces_an_equation_in_its_window` | 1 | 0 / 1 | 1 / 0 | assertion: assert (11 == 12) |
| F9 | `test_scenarios::test_spondylodiscitis_hashes_did_not_move` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |
| F9 | `test_reference_hashes::test_the_worlds_end_as_recorded` | 1 | 0 / 1 | 1 / 0 | assertion: trace / clock / end / classification / hash |

The machine-readable per-test record (JUnit XML of both runs, summarised) was produced by the commands in
`docs/validation/0.5.4-remediation/README.md`.
