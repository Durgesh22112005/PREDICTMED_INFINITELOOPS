"""Shared dataset contracts and managed asset boundaries."""
from hashlib import sha256
from pathlib import Path

from app.core.config import get_settings


class DatasetValidationError(ValueError):
    pass


def validate_mapping(mapping, target, group=None, time=None):
    if not isinstance(mapping, dict) or not mapping or not all(
        isinstance(key, str) and key.strip() and isinstance(value, str) and value.strip()
        for key, value in mapping.items()
    ) or not isinstance(target, str) or not target.strip():
        raise DatasetValidationError("Feature mapping and target column must be nonempty")
    reserved = {str(value).strip().casefold() for value in (target, group, time) if value}
    sources = [value.strip().casefold() for value in mapping.values()]
    if any(value in reserved for value in sources):
        raise DatasetValidationError("Target and split columns cannot be mapped as input features")
    if len(set(sources)) != len(sources):
        raise DatasetValidationError("Each input feature must map to a distinct column")
    markers = ("label", "outcome", "target", "future", "diagnosis", "ckd_stage", "death", "post_index")
    if any(marker in name.casefold() for name in (*mapping.keys(), *mapping.values()) for marker in markers):
        raise DatasetValidationError("Input mapping contains a possible outcome or post-index feature")


def managed_dataset_path(config):
    root = (Path(get_settings().data_directory).expanduser().resolve() / "datasets").resolve()
    path = Path(config.get("storage_path", "")).expanduser().resolve()
    if not path.is_relative_to(root) or path.suffix.casefold() != ".csv" or not path.is_file():
        raise DatasetValidationError("Dataset must reference an available managed CSV upload")
    if path.stat().st_size > get_settings().max_csv_upload_bytes:
        raise DatasetValidationError("Stored dataset exceeds the configured upload limit")
    expected = config.get("source_sha256")
    if expected and sha256(path.read_bytes()).hexdigest() != expected:
        raise DatasetValidationError("Stored dataset contents changed; import a new version")
    return path


def managed_model_path(value):
    root = (Path(get_settings().data_directory).expanduser().resolve() / "models").resolve()
    path = Path(value or "").expanduser().resolve()
    if not path.is_relative_to(root) or path.suffix != ".joblib" or not path.is_file():
        raise DatasetValidationError("Model artifact must be an available internally generated model")
    return path
