import importlib.metadata

import spadlstream


def test_version_matches_distribution_metadata() -> None:
    assert spadlstream.__version__ == importlib.metadata.version("spadlstream")
