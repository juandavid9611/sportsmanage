import os


def _env() -> str:
    return os.environ.get("ENV", "dev")

def _use_mangum() -> str:
    return os.environ.get("USE_MANGUM", "false")


def same_environment(*table_names: str | None) -> bool:
    """All tables belong to the same stack: either every name is dev (`-dev-`) or none is."""
    return len({"-dev-" in (name or "") for name in table_names}) <= 1
