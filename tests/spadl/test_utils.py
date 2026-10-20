import pandas as pd

from spadlstream import spadl


def test_add_names() -> None:
    actions = pd.DataFrame(
        {"type_id": [0, 21], "result_id": [1, 0], "bodypart_id": [1, 0]}, index=[10, 11]
    )
    named = spadl.add_names(actions)
    assert named.type_name.tolist() == ["pass", "dribble"]
    assert named.result_name.tolist() == ["success", "fail"]
    assert named.bodypart_name.tolist() == ["head", "foot"]
    assert named.index.tolist() == [10, 11]
    assert "type_name" not in actions.columns  # input unchanged


def test_add_names_replaces_existing_names() -> None:
    actions = pd.DataFrame(
        {"type_id": [0], "result_id": [1], "bodypart_id": [0], "type_name": ["x"]}
    )
    named = spadl.add_names(actions)
    assert named.type_name.tolist() == ["pass"]
    assert list(named.columns).count("type_name") == 1
