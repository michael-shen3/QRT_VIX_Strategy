from pathlib import Path
from qsec_client.sample_code import (
    Region,
    prepare_targets_file,
    upload_targets_file,
    validate_targets_file,
)


def submit_portfolios(cfg, targets, is_upload=False):
    """

    Args:
        cfg:
        targets:
        is_upload:

    Returns:

    """

    output_dir = Path(cfg["output_dir"]).expanduser()
    output_dir.mkdir(parents=True, exist_ok=True)

    group_id = cfg["group_id"]
    region = Region(cfg["region"])  # accepts "AMER"/"EMEA" or Region
    sftp_host = cfg["sftp_host"]
    sftp_port = cfg.get("sftp_port", 22)
    sftp_username = cfg["sftp_username"]
    private_key_path = Path(cfg["private_key_path"]).expanduser()

    ########################
    # generate targets csv #
    ########################
    targets_csv_path = prepare_targets_file(
        targets=targets,
        group_id=group_id,
        region=region,
        output_dir=output_dir,
    )

    print(f"[Submit Portfolio] Targets file created: {targets_csv_path}")

    # ---- validate ----
    errors = validate_targets_file(targets_csv_path)
    if errors:
        print("[Submit Portfolio] Validation errors:")
        for e in errors:
            print(f" - {e}")
        raise ValueError(f"Targets CSV validation failed with {len(errors)} error(s).")

    print("[Submit Portfolio] Validation passed")

    #####################
    # Upload (Optional) #
    #####################
    if not is_upload:
        print("[Submit Portfolio] Upload skipped")
        return targets_csv_path

    upload_targets_file(
        targets_csv_path=targets_csv_path,
        region=region,
        sftp_username=sftp_username,
        private_key_path=private_key_path,
        sftp_host=sftp_host,
        sftp_port=sftp_port,
    )
    print("[Submit Portfolio] Upload completed")

    return targets_csv_path

