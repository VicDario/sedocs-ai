"""The plan in the project model: its validation and the computed schedule."""
import copy
from datetime import date, timedelta

import pytest

from sedocs_ai.model import ModelError, Project, validate
from sedocs_ai.planning import PlanError, check, schedule

# 2027-01-04 is a Monday: the 9th and 10th are the first weekend.
MON = "2027-01-04"
TEAM = [{"id": "analyst", "name": "Jane Doe", "role": "Business analyst"},
        {"id": "manager", "name": "John Roe", "role": "QA lead"},
        {"name": "Sam Poe"}]


@pytest.fixture
def example_data(example_data) -> dict:
    """The example model as it is without planning: no plan, and a team whose members have no id."""
    example_data.pop("plan", None)
    example_data["team"] = [{"name": "Jane Doe", "role": "Business analyst"}, {"name": "John Roe", "role": "QA lead"}]
    return example_data


def task(task_id, **changes) -> dict:
    base = {"id": task_id, "name": f"Task {task_id}"}
    base.update(changes)
    return {key: value for key, value in base.items() if value is not None}


def plan(*tasks, **changes) -> dict:
    base = {"start": MON, "tasks": list(tasks)}
    base.update(changes)
    return {key: value for key, value in base.items() if value is not None}


def project_with(example_data, the_plan, team=None) -> Project:
    example_data["plan"] = the_plan
    if team is not None:
        example_data["team"] = copy.deepcopy(team)
    return Project(example_data)


def plan_issues(example_data, the_plan, team=None, level=None):
    """What the plan adds to the issues of the model without it."""
    without = {key: value for key, value in example_data.items() if key != "plan"}
    baseline = validate(Project(copy.deepcopy(without)))
    found = validate(project_with(example_data, the_plan, team))
    return [i for i in found if i not in baseline and (level is None or i.level == level)]


def errors_of(example_data, the_plan, team=None):
    return [(i.code, i.message) for i in plan_issues(example_data, the_plan, team, "error")]


def warnings_of(example_data, the_plan, team=None):
    return [(i.code, i.message) for i in plan_issues(example_data, the_plan, team, "warning")]


def only(found, code):
    return [message for found_code, message in found if found_code == code]


def sched(example_data, the_plan, team=None) -> dict:
    return schedule(project_with(example_data, the_plan, team))


def rows(result) -> dict:
    return {row["id"]: row for row in result["tasks"]}


def span(result, task_id):
    row = rows(result)[task_id]
    return row["start"], row["end"], row["duration"]


def d(day: int) -> date:
    return date(2027, 1, day)


# ---------------------------------------------------------------- the model without a plan
def test_a_model_without_a_plan_has_none_and_gives_the_issues_it_gave_before(example_data):
    project = Project(example_data)
    assert project.plan is None
    assert schedule(project) is None
    assert check(project) == []
    assert validate(project) == []          # the example model is clean in 0.4.1


def test_a_model_without_a_plan_keeps_every_issue_it_had(example_data):
    example_data["actors"].append({"id": "A9", "name": "Unused", "kind": "robot"})
    example_data["use_cases"][0]["requirements"] = ["FR-99"]
    before = [str(i) for i in validate(Project(copy.deepcopy(example_data)))]
    example_data["plan"] = None             # an empty `plan:` is no plan
    assert [str(i) for i in validate(Project(example_data))] == before and before


def test_a_team_without_ids_stays_valid(example_data):
    example_data["team"] = [{"name": "Jane Doe", "role": "Business analyst"}, {"name": "John Roe"}]
    assert validate(Project(example_data)) == []
    example_data["plan"] = plan(task("T1", duration=2))
    assert validate(Project(example_data)) == []


def test_a_team_member_with_a_duplicate_id_is_an_error_only_with_a_plan(example_data):
    example_data["team"] = [{"id": "a", "name": "Jane Doe"}, {"id": "a", "name": "John Roe"}]
    assert validate(Project(copy.deepcopy(example_data))) == []
    found = errors_of(example_data, plan(task("T1", duration=2)))
    assert [code for code, _ in found] == ["duplicate-id"]
    assert "team" in found[0][1] and "'a'" in found[0][1]


def test_the_plan_is_kept_as_written(example_data):
    written = plan(task("T1", duration=2))
    assert project_with(example_data, written).plan == written


@pytest.mark.parametrize("value", [[], "a plan", 5, [{"id": "T1"}], True])
def test_a_plan_that_is_not_a_mapping_is_a_model_error(example_data, value):
    example_data["plan"] = value
    with pytest.raises(ModelError, match="'plan' must be a mapping"):
        Project(example_data)


# ---------------------------------------------------------------- errors of the structure
def test_a_plan_without_tasks_is_an_error(example_data):
    for the_plan in ({"start": MON}, {"start": MON, "tasks": []}, {}):
        found = errors_of(example_data, the_plan)
        assert [code for code, _ in found] == ["missing-field"], the_plan
        assert "plan" in found[0][1] and "tasks" in found[0][1]


def test_a_task_without_id_or_name_is_named_by_its_breakdown_code(example_data):
    the_plan = plan(task("T1", duration=2), {"name": "No id", "duration": 2, "start": MON},
                    task("T3", tasks=[{"id": "T3.1", "duration": 2}, {"name": "Nameless id-less", "tasks": [{"duration": 1}]}]))
    found = errors_of(example_data, the_plan)
    missing = only(found, "missing-field")
    assert len(missing) == 4 and len(found) == len(missing)
    assert any("task number 2" in message and "no id" in message for message in missing)
    assert any("task 'T3.1'" in message and "no name" in message for message in missing)
    assert any("task number 3.2" in message and "no id" in message for message in missing)
    assert any("task number 3.2.1" in message and "no id" in message for message in missing)


def test_duplicate_task_ids_are_an_error_at_every_depth(example_data):
    the_plan = plan(task("T1", duration=2), task("T2", tasks=[task("T1", duration=2), task("T2", duration=1), task("T3", duration=1)]),
                    task("T3", duration=1))
    found = errors_of(example_data, the_plan)
    assert [code for code, _ in found] == ["duplicate-id"] * 3
    assert [("'T1'" in m, "'T2'" in m, "'T3'" in m) for m in only(found, "duplicate-id")] == [(True, False, False), (False, True, False), (False, False, True)]


def test_a_dependency_on_an_id_that_is_not_a_task_is_an_error(example_data):
    found = errors_of(example_data, plan(task("T1", duration=2, depends_on=["T9", "T1.5"]), task("T2", duration=1, depends_on="T1")))
    assert [code for code, _ in found] == ["unknown-task", "unknown-task"]
    assert "task 'T1'" in found[0][1] and "'T9'" in found[0][1]
    assert "'T1.5'" in found[1][1]


@pytest.mark.parametrize("target, what", [("T1", "itself"), ("T1.1", "descendant"), ("T0", "ancestor")])
def test_a_task_that_depends_on_itself_an_ancestor_or_a_descendant_is_an_error(example_data, target, what):
    the_plan = plan(task("T0", tasks=[task("T1", depends_on=target, tasks=[task("T1.1", duration=2)])]))
    found = errors_of(example_data, the_plan)
    assert [code for code, _ in found] == ["self-reference"], what
    assert "task 'T1'" in found[0][1] and f"'{target}'" in found[0][1]


def test_a_cycle_among_dependencies_names_the_tasks_of_the_cycle(example_data):
    the_plan = plan(task("A", duration=1, depends_on="C"), task("B", duration=1, depends_on="A"),
                    task("C", duration=1, depends_on="B"), task("D", duration=1, depends_on="C"))
    found = errors_of(example_data, the_plan)
    assert [code for code, _ in found] == ["dependency-cycle"]
    assert all(f"'{name}'" in found[0][1] or name in found[0][1] for name in "ABC") and "D" not in found[0][1].replace("dependenc", "")


def test_a_cycle_through_a_summary_task_is_found(example_data):
    the_plan = plan(task("A", duration=1, depends_on="S"), task("S", tasks=[task("B", duration=1, depends_on="A")]))
    found = errors_of(example_data, the_plan)
    assert [code for code, _ in found] == ["dependency-cycle"]
    assert "A" in found[0][1] and "B" in found[0][1]


def test_a_cycle_through_an_inherited_dependency_is_found(example_data):
    the_plan = plan(task("S", depends_on="X", tasks=[task("S1", duration=1)]), task("X", duration=1, depends_on="S1"))
    found = errors_of(example_data, the_plan)
    assert [code for code, _ in found] == ["dependency-cycle"]


def test_a_long_chain_written_from_its_last_task_is_scheduled(example_data):
    count = 1500                                            # deeper than the call stack of the interpreter
    the_plan = plan(*[task(f"T{n}", duration=1, depends_on=f"T{n + 1}" if n + 1 < count else None) for n in range(count)])
    assert errors_of(copy.deepcopy(example_data), the_plan) == []
    found = rows(sched(example_data, the_plan))
    assert found[f"T{count - 1}"]["start"] == date(2027, 1, 4)
    assert found["T0"]["end"] == date(2027, 1, 4) + timedelta(days=299 * 7 + 4)        # 1500 working days: 299 weeks and 5 days


def test_a_long_cycle_is_reported_as_a_cycle(example_data):
    count = 1500
    the_plan = plan(*[task(f"T{n}", duration=1, depends_on=f"T{(n + 1) % count}") for n in range(count)])
    assert [code for code, _ in errors_of(example_data, the_plan)] == ["dependency-cycle"]


def test_a_task_that_cannot_get_a_start_is_an_error(example_data):
    the_plan = plan(task("T1", duration=2), start=None)
    found = errors_of(example_data, the_plan)
    assert [code for code, _ in found] == ["task-no-start"] and "task 'T1'" in found[0][1]


def test_a_start_comes_from_a_written_start_a_dependency_an_inherited_one_or_the_plan_start(example_data):
    the_plan = plan(task("T1", duration=2, start=MON), task("T2", duration=2, depends_on="T1"),
                    task("S", depends_on="T1", tasks=[task("S1", duration=2)]), start=None)
    assert errors_of(example_data, the_plan) == []
    assert errors_of(example_data, plan(task("T1", duration=2))) == []


def test_a_leaf_task_that_is_not_a_milestone_needs_an_end_or_a_duration(example_data):
    the_plan = plan(task("T1"), task("M", milestone=True), task("S", tasks=[task("S1")]), task("T2", end="2027-01-08"))
    found = errors_of(example_data, the_plan)
    assert [code for code, _ in found] == ["task-no-end", "task-no-end"]
    assert "task 'T1'" in found[0][1] and "task 'S1'" in found[1][1]


@pytest.mark.parametrize("changes, fragment", [
    ({"end": "2027-01-08", "duration": 3}, "end"),
    ({"start": "2027-01-08", "end": "2027-01-05"}, "before"),
    ({"milestone": True, "end": "2027-01-08"}, "milestone"),
    ({"milestone": True, "duration": 3}, "milestone"),
    ({"duration": 0}, "duration"),
    ({"duration": -2}, "duration"),
    ({"duration": 2.5}, "duration"),
    ({"duration": "3"}, "duration"),
    ({"duration": True}, "duration"),
    ({"duration": [3]}, "duration"),
    ({"duration": 10 ** 9}, "duration"),
    ({"start": 20270104, "duration": 2}, "start"),
    ({"start": "next Monday", "duration": 2}, "start"),
    ({"start": "2027-02-30", "duration": 2}, "start"),
    ({"start": ["2027-01-04"], "duration": 2}, "start"),
    ({"duration": 2, "end": 7}, "end"),
    ({"duration": 2, "milestone": "yes"}, "milestone"),
])
def test_a_leaf_task_with_a_wrong_value_is_an_invalid_value(example_data, changes, fragment):
    found = errors_of(example_data, plan(task("T1", **changes)))
    assert [code for code, _ in found] == ["invalid-value"], changes
    assert "task 'T1'" in found[0][1] and fragment in found[0][1], found


@pytest.mark.parametrize("key, value", [("start", MON), ("end", "2027-01-08"), ("duration", 3), ("milestone", True), ("milestone", False)])
def test_a_summary_task_may_not_have_start_end_duration_or_milestone(example_data, key, value):
    found = errors_of(example_data, plan(task("S", **{key: value}, tasks=[task("S1", duration=2)])))
    assert [code for code, _ in found] == ["invalid-value"]
    assert "task 'S'" in found[0][1] and "summary" in found[0][1] and key in found[0][1]


def test_an_end_before_the_computed_start_is_an_invalid_value(example_data):
    the_plan = plan(task("T1", duration=5), task("T2", depends_on="T1", end="2027-01-06"))
    found = errors_of(example_data, the_plan)
    assert [code for code, _ in found] == ["invalid-value"] and "task 'T2'" in found[0][1] and "before" in found[0][1]
    assert found[0][1].endswith("that its dependencies allow")


def test_an_end_before_the_start_of_the_plan_names_the_plan(example_data):
    found = errors_of(example_data, plan(task("T1", end="2026-12-30")))
    assert found == [("invalid-value", "task 'T1': end 2026-12-30 is before 2027-01-04, the first working day of the plan")]


def test_a_task_id_of_only_spaces_is_a_missing_id(example_data):
    found = errors_of(example_data, plan(task("   ", duration=1)))
    assert [code for code, _ in found] == ["missing-field"] and found[0][1].endswith("has no id")


@pytest.mark.parametrize("value", [5, "mon", [], ["monday"], ["mon", 3], ["Mon"], [["mon"]], {"mon": 1}])
def test_a_wrong_working_days_value_is_an_invalid_value(example_data, value):
    found = errors_of(example_data, plan(task("T1", duration=2), working_days=value))
    assert [code for code, _ in found] == ["invalid-value"], value
    assert "working_days" in found[0][1]


@pytest.mark.parametrize("value", ["2027-01-06", 5, ["not a date"], [20270106], [{"a": 1}], [["2027-01-06"]]])
def test_a_wrong_holidays_value_is_an_invalid_value(example_data, value):
    found = errors_of(example_data, plan(task("T1", duration=2), holidays=value))
    assert [code for code, _ in found] == ["invalid-value"], value
    assert "holidays" in found[0][1]


@pytest.mark.parametrize("value", ["2027", 20270104, ["2027-01-04"], True])
def test_a_wrong_plan_start_is_an_invalid_value(example_data, value):
    found = errors_of(example_data, plan(task("T1", duration=2), start=value))
    assert [code for code, _ in found] == ["invalid-value"], value
    assert "plan.start" in found[0][1]


@pytest.mark.parametrize("value", [["manager", "analyst"], [], "", {"id": "manager"}, True])
def test_accountable_must_be_exactly_one_id(example_data, value):
    found = errors_of(example_data, plan(task("T1", duration=2, accountable=value)), TEAM)
    assert [code for code, _ in found] == ["invalid-value"], value
    assert "task 'T1'" in found[0][1] and "accountable" in found[0][1]


@pytest.mark.parametrize("key", ["responsible", "accountable", "consulted", "informed"])
def test_a_responsibility_that_names_an_id_that_is_not_a_team_member_is_an_error(example_data, key):
    value = "ghost" if key == "accountable" else ["analyst", "ghost"]
    found = errors_of(example_data, plan(task("T1", duration=2, **{key: value})), TEAM)
    assert [code for code, _ in found] == ["unknown-team-member"], key
    assert "task 'T1'" in found[0][1] and key in found[0][1] and "'ghost'" in found[0][1]


def test_a_member_without_an_id_cannot_be_named(example_data):
    found = errors_of(example_data, plan(task("T1", duration=2, responsible="Sam Poe")), TEAM)
    assert [code for code, _ in found] == ["unknown-team-member"] and "'Sam Poe'" in found[0][1]
    found = errors_of(example_data, plan(task("T1", duration=2, responsible="analyst")), [{"name": "Jane Doe"}])     # no ids at all
    assert [code for code, _ in found] == ["unknown-team-member"]


def test_a_summary_task_may_name_team_members(example_data):
    the_plan = plan(task("S", responsible="analyst", accountable="manager", tasks=[task("S1", duration=2, responsible="analyst", accountable="manager")]))
    assert errors_of(example_data, the_plan, TEAM) == [] and warnings_of(example_data, the_plan, TEAM) == []


def test_an_unknown_key_in_the_plan_or_in_a_task_is_an_error(example_data):
    the_plan = plan(task("T1", duration=2, owner="analyst", lenght=3), task("T2", duration=1), deadline="2027-03-01")
    found = errors_of(example_data, the_plan)
    assert [code for code, _ in found] == ["unknown-key", "unknown-key"]
    assert "plan" in found[0][1] and "deadline" in found[0][1]
    assert "task 'T1'" in found[1][1] and "lenght" in found[1][1] and "owner" in found[1][1]


# ---------------------------------------------------------------- warnings
@pytest.mark.parametrize("start", ["2027-01-07", "2027-01-08"])
def test_a_written_start_not_after_the_end_of_a_dependency_is_a_warning(example_data, start):
    the_plan = plan(task("T1", duration=5), task("T2", duration=2, depends_on="T1", start=start))
    found = warnings_of(example_data, the_plan)
    assert [code for code, _ in found] == ["starts-before-dependency"]
    assert "task 'T2'" in found[0][1] and "'T1'" in found[0][1] and start in found[0][1] and "2027-01-08" in found[0][1]
    assert errors_of(example_data, the_plan) == []


def test_a_written_start_after_the_end_of_a_dependency_is_not_a_warning(example_data):
    the_plan = plan(task("T1", duration=5), task("T2", duration=2, depends_on="T1", start="2027-01-11"))
    assert warnings_of(example_data, the_plan) == []


def test_a_written_start_is_checked_against_an_inherited_dependency_and_a_summary_end(example_data):
    the_plan = plan(task("T0", duration=5), task("S", depends_on="T0", tasks=[task("S1", duration=2, start="2027-01-06")]),
                    task("X", duration=1, start="2027-01-07", depends_on="S"))
    found = warnings_of(example_data, the_plan)
    assert [code for code, _ in found] == ["starts-before-dependency", "starts-before-dependency"]
    assert "task 'S1'" in found[0][1] and "'T0'" in found[0][1]
    assert "task 'X'" in found[1][1] and "'S'" in found[1][1]


def test_a_milestone_written_on_the_end_of_its_dependency_is_not_a_warning(example_data):
    the_plan = plan(task("T1", duration=5), task("M", milestone=True, depends_on="T1", start="2027-01-08"))
    assert warnings_of(example_data, the_plan) == []
    the_plan = plan(task("T1", duration=5), task("M", milestone=True, depends_on="T1", start="2027-01-07"))
    assert [code for code, _ in warnings_of(example_data, the_plan)] == ["starts-before-dependency"]


def test_a_written_start_or_end_on_a_day_that_is_not_worked_is_a_warning(example_data):
    the_plan = plan(task("T1", start="2027-01-09", duration=1),            # a Saturday
                    task("T2", start=MON, end="2027-01-10"),                # a Sunday
                    task("T3", start="2027-01-06", duration=1, ), start=MON, holidays=["2027-01-06"])
    found = warnings_of(example_data, the_plan)
    assert [code for code, _ in found] == ["non-working-date"] * 3
    assert "task 'T1'" in found[0][1] and "start" in found[0][1] and "2027-01-09" in found[0][1]
    assert "task 'T2'" in found[1][1] and "end" in found[1][1] and "2027-01-10" in found[1][1]
    assert "task 'T3'" in found[2][1] and "2027-01-06" in found[2][1]


def test_a_start_that_is_not_a_working_day_by_the_plan_is_checked_against_its_working_days(example_data):
    the_plan = plan(task("T1", start="2027-01-09", duration=1), working_days=["mon", "tue", "wed", "thu", "fri", "sat"])
    assert warnings_of(example_data, the_plan) == []


def test_leaf_tasks_without_responsible_or_accountable_are_warned_only_when_someone_is_named(example_data):
    the_plan = plan(task("S", tasks=[task("S1", duration=2, responsible="analyst", accountable="manager"),
                                     task("S2", duration=2, accountable="manager"),
                                     task("S3", duration=2, responsible="analyst"),
                                     task("S4", duration=2, consulted="analyst")]))
    found = warnings_of(example_data, the_plan, TEAM)
    assert [code for code, _ in found] == ["task-no-responsible", "task-no-accountable", "task-no-responsible", "task-no-accountable"]
    assert "task 'S2'" in found[0][1] and "task 'S3'" in found[1][1]
    assert "task 'S4'" in found[2][1] and "task 'S4'" in found[3][1]
    assert not any("task 'S'" in message or "task 'S1'" in message for _, message in found)


def test_nobody_named_means_no_responsibility_warning(example_data):
    the_plan = plan(task("T1", duration=2), task("T2", duration=2, depends_on="T1"))
    assert warnings_of(example_data, the_plan, TEAM) == [] and warnings_of(example_data, the_plan) == []


def test_a_milestone_is_an_event_and_gets_no_responsibility_warning(example_data):
    the_plan = plan(task("T1", duration=2, responsible="analyst", accountable="manager"), task("M", milestone=True, depends_on="T1"))
    assert warnings_of(example_data, the_plan, TEAM) == []


def test_a_clean_plan_has_no_issues(example_data):
    the_plan = plan(task("T1", duration=5, responsible=["analyst"], accountable="manager"),
                    task("T2", duration=3, depends_on="T1", responsible="analyst", accountable="manager", informed=["manager"]),
                    task("M", milestone=True, depends_on="T2", responsible="analyst", accountable="manager"))
    assert plan_issues(example_data, the_plan, TEAM) == []


# ---------------------------------------------------------------- the schedule
def test_schedule_is_none_without_a_plan_and_a_plan_with_errors_raises_a_plan_error(example_data):
    assert schedule(Project(example_data)) is None
    with pytest.raises(PlanError) as raised:
        sched(example_data, plan(task("T1"), task("T2", depends_on="T9")))
    message = str(raised.value)
    assert "task 'T1'" in message and "error" in message and "\n" not in message and "Traceback" not in message


def test_a_task_starts_on_the_plan_start_and_a_duration_counts_working_days(example_data):
    result = sched(example_data, plan(task("T1", duration=1), task("T2", duration=5), task("T3", duration=6)))
    assert span(result, "T1") == (d(4), d(4), 1)
    assert span(result, "T2") == (d(4), d(8), 5)
    assert span(result, "T3") == (d(4), d(11), 6)               # over the weekend
    assert (result["start"], result["end"]) == (d(4), d(11))


def test_a_duration_counts_across_a_weekend_from_any_day(example_data):
    result = sched(example_data, plan(task("T1", start="2027-01-07", duration=3)))
    assert span(result, "T1") == (d(7), d(11), 3)


def test_a_holiday_is_not_worked(example_data):
    result = sched(example_data, plan(task("T1", duration=4), task("T2", duration=2, depends_on="T1"), holidays=["2027-01-06"]))
    assert span(result, "T1") == (d(4), d(8), 4)                # Monday, Tuesday, Thursday, Friday
    result = sched(example_data, plan(task("T1", duration=2), task("T2", duration=1, depends_on="T1"), holidays=["2027-01-06", d(7)]))
    assert span(result, "T1") == (d(4), d(5), 2) and span(result, "T2") == (d(8), d(8), 1)


def test_working_days_default_to_monday_to_friday_and_can_be_changed(example_data):
    result = sched(example_data, plan(task("T1", duration=7), working_days=["mon", "tue", "wed", "thu", "fri", "sat"]))
    assert span(result, "T1") == (d(4), d(11), 7)
    result = sched(example_data, plan(task("T1", duration=3), task("T2", duration=1, depends_on="T1"), working_days=["mon", "wed"]))
    assert span(result, "T1") == (d(4), d(11), 3) and span(result, "T2") == (d(13), d(13), 1)


def test_a_plan_start_on_a_day_that_is_not_worked_moves_to_the_next_working_day(example_data):
    result = sched(example_data, plan(task("T1", duration=2), task("M", milestone=True), start="2027-01-09"))
    assert span(result, "T1") == (d(11), d(12), 2) and span(result, "M") == (d(11), d(11), 0)


def test_a_dependency_starts_the_task_on_the_first_working_day_after_its_end(example_data):
    result = sched(example_data, plan(task("T1", duration=5), task("T2", duration=2, depends_on="T1"),
                                      task("T3", duration=1, depends_on=["T2"])))
    assert span(result, "T2") == (d(11), d(12), 2)
    assert span(result, "T3") == (d(13), d(13), 1)
    assert (result["start"], result["end"]) == (d(4), d(13))


def test_the_start_follows_the_latest_end_among_the_dependencies(example_data):
    result = sched(example_data, plan(task("T1", duration=2), task("T2", duration=5), task("T3", duration=3), task("T4", duration=1, depends_on=["T1", "T3", "T2"])))
    assert span(result, "T4") == (d(11), d(11), 1)


def test_a_dependency_does_not_start_before_a_dependency_that_ends_later_than_the_plan_start(example_data):
    result = sched(example_data, plan(task("T1", duration=2, start="2027-01-18"), task("T2", duration=1, depends_on="T1")))
    assert span(result, "T1") == (date(2027, 1, 18), date(2027, 1, 19), 2)
    assert span(result, "T2") == (date(2027, 1, 20), date(2027, 1, 20), 1)


def test_a_written_start_is_kept_as_written_even_when_it_is_not_worked_or_before_a_dependency(example_data):
    result = sched(example_data, plan(task("T1", duration=5), task("T2", duration=1, depends_on="T1", start="2027-01-06"),
                                      task("T3", duration=1, start="2027-01-09")))
    assert span(result, "T2") == (d(6), d(6), 1)
    assert span(result, "T3") == (d(9), d(11), 1)               # the Saturday is kept, the day worked is the Monday


def test_a_written_end_is_kept_and_the_duration_counts_the_working_days_between_both_dates(example_data):
    result = sched(example_data, plan(task("T1", end="2027-01-08"), task("T2", start="2027-01-07", end="2027-01-12"),
                                      task("T3", start=MON, end="2027-01-10")))
    assert span(result, "T1") == (d(4), d(8), 5)
    assert span(result, "T2") == (d(7), d(12), 4)               # Thursday, Friday, Monday, Tuesday
    assert span(result, "T3") == (d(4), d(10), 5)               # a written end on a Sunday is kept


def test_a_written_end_with_a_start_from_a_dependency(example_data):
    result = sched(example_data, plan(task("T1", duration=3), task("T2", depends_on="T1", end="2027-01-12")))
    assert span(result, "T2") == (d(7), d(12), 4)


def test_a_milestone_is_a_point_in_time_with_duration_zero(example_data):
    result = sched(example_data, plan(task("M1", milestone=True), task("T1", duration=5), task("T2", duration=3),
                                      task("M2", milestone=True, depends_on=["T1", "T2"]), task("T3", duration=2, depends_on="M2"),
                                      task("M3", milestone=True, start="2027-02-01")))
    assert span(result, "M1") == (d(4), d(4), 0)
    assert span(result, "M2") == (d(8), d(8), 0)                # the latest end itself
    assert span(result, "T3") == (d(11), d(12), 2)              # after the milestone
    assert span(result, "M3") == (date(2027, 2, 1), date(2027, 2, 1), 0)
    assert rows(result)["M2"]["milestone"] is True and rows(result)["M2"]["summary"] is False
    assert rows(result)["T1"]["milestone"] is False


def test_a_summary_task_spans_its_subtasks(example_data):
    the_plan = plan(task("T1", tasks=[task("T1.1", duration=5), task("T1.2", duration=3, depends_on="T1.1"), task("T1.3", duration=2)]))
    result = sched(example_data, the_plan)
    assert span(result, "T1") == (d(4), d(13), 8)               # the working days of the span
    assert rows(result)["T1"]["summary"] is True and rows(result)["T1"]["milestone"] is False
    assert (result["start"], result["end"]) == (d(4), d(13))


def test_a_summary_task_spans_several_levels_and_milestones(example_data):
    the_plan = plan(task("A", tasks=[task("A1", tasks=[task("A1a", duration=2), task("A1b", duration=4, depends_on="A1a")]), task("Am", milestone=True, depends_on="A1")]))
    result = sched(example_data, the_plan)
    assert span(result, "A1") == (d(4), d(11), 6)
    assert span(result, "Am") == (d(11), d(11), 0)
    assert span(result, "A") == (d(4), d(11), 6)


def test_a_dependency_on_a_summary_task_waits_for_its_end(example_data):
    the_plan = plan(task("T1", tasks=[task("T1.1", duration=5), task("T1.2", duration=3, depends_on="T1.1")]),
                    task("T2", duration=2, depends_on="T1"))
    result = sched(example_data, the_plan)
    assert span(result, "T2") == (d(14), d(15), 2)


def test_a_dependency_written_on_a_summary_task_applies_to_every_task_under_it(example_data):
    the_plan = plan(task("T0", duration=2),
                    task("T1", depends_on="T0", tasks=[task("T1.1", duration=2), task("T1.2", duration=3, tasks=None),
                                                      task("T1.3", tasks=[task("T1.3.1", duration=1)]),
                                                      task("T1.4", milestone=True)]))
    result = sched(example_data, the_plan)
    assert span(result, "T1.1") == (d(6), d(7), 2)
    assert span(result, "T1.2") == (d(6), d(8), 3)
    assert span(result, "T1.3.1") == (d(6), d(6), 1)
    assert span(result, "T1.4") == (d(5), d(5), 0)              # a milestone starts on the end itself
    assert span(result, "T1") == (d(5), d(8), 4)
    assert rows(result)["T1"]["depends_on"] == ["T0"]            # only what was written
    assert rows(result)["T1.1"]["depends_on"] == [] and rows(result)["T1.3.1"]["depends_on"] == []


def test_inherited_dependencies_add_to_the_written_ones(example_data):
    the_plan = plan(task("T0", duration=2), task("T9", duration=6),
                    task("T1", depends_on="T0", tasks=[task("T1.1", duration=2, depends_on="T9"), task("T1.2", duration=1)]))
    result = sched(example_data, the_plan)
    assert span(result, "T1.1") == (d(12), d(13), 2) and span(result, "T1.2") == (d(6), d(6), 1)


def test_the_outline_order_codes_levels_parents_and_children(example_data):
    the_plan = plan(task("T1", tasks=[task("T1.1", duration=1), task("T1.2", tasks=[task("T1.2.1", duration=1)])]),
                    task("T2", duration=2), task("T3", tasks=[task("T3.1", duration=1)]))
    result = sched(example_data, the_plan)
    assert [row["id"] for row in result["tasks"]] == ["T1", "T1.1", "T1.2", "T1.2.1", "T2", "T3", "T3.1"]
    assert [row["code"] for row in result["tasks"]] == ["1", "1.1", "1.2", "1.2.1", "2", "3", "3.1"]
    assert [row["level"] for row in result["tasks"]] == [1, 2, 2, 3, 1, 1, 2]
    assert [row["parent"] for row in result["tasks"]] == [None, "T1", "T1", "T1.2", None, None, "T3"]
    assert rows(result)["T1"]["children"] == ["T1.1", "T1.2"] and rows(result)["T1.2"]["children"] == ["T1.2.1"]
    assert rows(result)["T2"]["children"] == [] and [row["name"] for row in result["tasks"]][0] == "Task T1"


def test_the_outline_follows_the_order_written_not_the_dates(example_data):
    result = sched(example_data, plan(task("B", duration=2, depends_on="A"), task("A", duration=2)))
    assert [row["id"] for row in result["tasks"]] == ["B", "A"]
    assert span(result, "B") == (d(6), d(7), 2)


def test_a_row_holds_exactly_the_fields_of_the_contract(example_data):
    result = sched(example_data, plan(task("T1", duration=2, responsible="analyst", accountable="manager", consulted=["analyst", "manager"], informed="manager")), TEAM)
    assert set(result) == {"start", "end", "tasks", "team"}
    assert set(result["tasks"][0]) == {"id", "code", "name", "level", "parent", "children", "summary", "milestone", "start", "end", "duration",
                                        "depends_on", "responsible", "accountable", "consulted", "informed"}
    row = result["tasks"][0]
    assert (row["responsible"], row["accountable"], row["consulted"], row["informed"]) == (["analyst"], "manager", ["analyst", "manager"], ["manager"])
    assert type(row["start"]) is date and type(result["start"]) is date


def test_the_defaults_of_a_row_without_responsibilities(example_data):
    row = sched(example_data, plan(task("T1", duration=2))) ["tasks"][0]
    assert (row["responsible"], row["accountable"], row["consulted"], row["informed"], row["depends_on"]) == ([], None, [], [], [])


def test_the_team_of_the_schedule_holds_the_members_that_have_an_id(example_data):
    result = sched(example_data, plan(task("T1", duration=2)), TEAM)
    assert result["team"] == [{"id": "analyst", "name": "Jane Doe", "role": "Business analyst"},
                              {"id": "manager", "name": "John Roe", "role": "QA lead"}]
    assert sched(example_data, plan(task("T1", duration=2)), [{"name": "Jane Doe"}])["team"] == []


def test_dates_may_be_written_as_yaml_dates_or_as_text(example_data):
    the_plan = plan(task("T1", start=d(6), end="2027-01-07"), task("T2", duration=1, depends_on="T1"), start=d(4), holidays=[d(8), "2027-01-11"])
    result = sched(example_data, the_plan)
    assert span(result, "T1") == (d(6), d(7), 2)
    assert span(result, "T2") == (d(12), d(12), 1)


def test_a_model_loaded_from_yaml_text_gets_the_same_schedule(example_data, tmp_path):
    import yaml

    from sedocs_ai.model import load_project

    example_data["plan"] = yaml.safe_load("start: 2027-01-04\nholidays: [2027-01-06]\ntasks:\n  - {id: T1, name: One, duration: 4}\n")
    path = tmp_path / "project.yaml"
    path.write_text(yaml.safe_dump(example_data, sort_keys=False), encoding="utf-8")
    assert span(schedule(load_project(path)), "T1") == (d(4), d(8), 4)


def test_the_schedule_is_the_same_every_time(example_data):
    project = project_with(example_data, plan(task("T1", duration=3), task("T2", depends_on="T1", duration=2)), TEAM)
    assert schedule(project) == schedule(project)


def test_a_date_beyond_the_calendar_is_an_error_not_a_traceback(example_data):
    found = errors_of(example_data, plan(task("T1", start="9999-12-30", duration=50)))
    assert [code for code, _ in found] == ["invalid-value"] and "task 'T1'" in found[0][1]


# ---------------------------------------------------------------- malformed plans never raise anything else
MALFORMED = [
    {"tasks": "T1"},
    {"tasks": {"id": "T1", "name": "One"}},
    {"tasks": [1, "two", None, [], {"id": "T1"}]},
    {"tasks": [{"id": "T1", "name": "One", "tasks": "x"}]},
    {"tasks": [{"id": "T1", "name": "One", "tasks": {"id": "T2"}}]},
    {"tasks": [{"id": "T1", "name": "One", "tasks": [3, None, {"id": "T1.1", "name": "x", "tasks": [[]]}]}]},
    {"tasks": [{"id": ["T1"], "name": {"a": 1}, "duration": 2}]},
    {"tasks": [{"id": "T1", "name": "One", "start": 20270104, "end": 3.5, "duration": "x", "milestone": 1}]},
    {"tasks": [{"id": "T1", "name": "One", "depends_on": [{}, [], None, 5, "T1"]}]},
    {"tasks": [{"id": "T1", "name": "One", "depends_on": {"a": 1}, "responsible": {"a": 1}, "accountable": [["x"]], "consulted": [[]], "informed": 5}]},
    {"tasks": [{"id": 1, "name": 2, "duration": 2}, {"id": "1", "name": "again", "duration": 1, "depends_on": 1}]},
    {"start": [], "working_days": {}, "holidays": 5, "tasks": [{"id": "T1", "name": "One", "duration": 1}]},
    {"start": 5, "working_days": [None], "holidays": [None, [], {}], "tasks": [{"id": "T1", "name": "One", "duration": 1}]},
    {"start": MON, "working_days": "mon", "tasks": [{"id": "T1", "name": "One", "duration": 1}]},
    {"tasks": [{"id": "T1", "name": "One", "duration": 1, "start": None, "end": None, "depends_on": None, "responsible": None, "accountable": None}]},
    {"tasks": [{"id": "T1", "name": "One", "duration": 1}], "team": "x", "other": [1]},
    {1: "numeric key", "tasks": [{"id": "T1", "name": "One", "duration": 1, 2: "x"}]},
    {"start": MON, "tasks": [{"id": "T1", "name": "One", "duration": 10 ** 30}]},
]


@pytest.mark.parametrize("the_plan", MALFORMED)
def test_a_malformed_plan_never_raises_anything_but_a_model_error_or_issues(example_data, the_plan):
    example_data["plan"] = the_plan
    try:
        project = Project(example_data)
        found = validate(project)
    except ModelError:
        return
    assert all(issue.level in ("error", "warning") and issue.message for issue in found)
    try:
        result = schedule(project)
    except PlanError as exc:
        assert str(exc) and "Traceback" not in str(exc)
        assert any(issue.level == "error" for issue in found)
    else:
        assert result is None or not any(issue.level == "error" for issue in found)


@pytest.mark.parametrize("team", [[{"id": ["a"], "name": "x"}], [{"id": {"a": 1}}], [{"id": None, "name": "x"}, {"id": 5}], [{"id": 5, "name": "x"}, {"id": "5"}]])
def test_a_malformed_team_id_never_raises_anything_but_a_model_error_or_issues(example_data, team):
    example_data["team"] = team
    example_data["plan"] = plan(task("T1", duration=2, responsible="5"))
    try:
        found = validate(Project(example_data))
    except ModelError:
        return
    assert all(issue.level in ("error", "warning") for issue in found)


def test_a_team_member_id_that_is_a_number_is_read_as_text(example_data):
    result = sched(example_data, plan(task("T1", duration=2, responsible=7, accountable="7")), [{"id": 7, "name": "Jane Doe"}])
    assert result["tasks"][0]["responsible"] == ["7"] and result["team"][0]["id"] == "7"
