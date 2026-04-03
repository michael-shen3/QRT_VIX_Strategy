import json

from utils.path_info import config_path
from pathlib import Path


def load_portfolio_submission_cfg(cfg_file_name: str = "default") -> dict:
    """
    Load and validate the team configuration JSON.

    This function is intended to be treated as a black box by callers.

    Args:
        cfg_file_name (str):
            - "default" will load <config_path>/group.json
            - otherwise treated as a filename under <config_path>
    Returns:
         cfg (dict): A validated configuration dictionary.

    """

    if cfg_file_name == "default":
        path = Path(config_path, "portfolio_submission", "group.json")
    else:
        path = Path(config_path, "portfolio_submission", cfg_file_name)

    path = path.expanduser()

    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    with path.open("r") as f:
        cfg = json.load(f)

    required_keys = [
        "group_id",
        "region",
        "output_dir",
        "sftp_host",
        "sftp_port",
        "sftp_username",
        "private_key_path",
    ]

    missing = [k for k in required_keys if k not in cfg]
    if missing:
        raise ValueError(f"Missing required config fields: {missing}")

    # expand user paths
    cfg["output_dir"] = str(Path(cfg["output_dir"]).expanduser())
    cfg["private_key_path"] = str(Path(cfg["private_key_path"]).expanduser())

    # basic sanity checks
    if cfg["region"] not in {"AMER", "EMEA"}:
        raise ValueError("region must be either 'AMER' or 'EMEA'")

    if not cfg["group_id"]:
        raise ValueError("group_id cannot be empty")

    return cfg


def load_strategy_cfg(cfg_file_name: str = "default") -> dict:
    """
    Strategy config is intentionally flexible.
    For the demo it can return {}.
    Teams can later add parameters like universe, risk limits, rebalance freq, etc.
    """
    if cfg_file_name == "default":
        path = Path(config_path, "strategy", "strategy.json")
    else:
        path = Path(config_path, "strategy", cfg_file_name)

    path = path.expanduser()
    if not path.exists():
        return {}

    try:
        with path.open("r") as f:
            cfg = json.load(f)
        return cfg if cfg is not None else {}
    except json.JSONDecodeError:
        print(f"Strategy config at {path} is empty or invalid JSON. Using empty config.")
        return {}

