"""Leakage-aware, optional scikit-learn training pipeline for verified datasets."""

from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.intelligence import DatasetVersion, ModelEvaluation, ModelVersion


class TrainingUnavailable(ValueError):
    """Dataset or runtime dependencies are not suitable for training."""

    def __init__(self, message: str, status_code: str = "DATASET_NOT_CONFIGURED"):
        super().__init__(message)
        self.status_code = status_code


def train_verified_dataset(db: Session, dataset: DatasetVersion, algorithm: str) -> dict:
    if dataset.status != "configured" or dataset.label_verification_status.casefold() != "verified":
        raise TrainingUnavailable("Dataset must have verified labels and a valid import report")
    config = dataset.config
    groups = config.get("patient_group_column")
    time_column = config.get("time_column")
    if not groups and not time_column:
        raise TrainingUnavailable("A patient group or temporal split column is required to prevent leakage")
    try:
        import joblib
        from sklearn.ensemble import RandomForestClassifier
        from sklearn.impute import SimpleImputer
        from sklearn.linear_model import LogisticRegression
        from sklearn.metrics import (accuracy_score, average_precision_score, confusion_matrix,
                                     f1_score, precision_score, recall_score, roc_auc_score, brier_score_loss)
        from sklearn.model_selection import GroupShuffleSplit
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
    except ImportError as exc:
        raise TrainingUnavailable("Install the declared scikit-learn and joblib dependencies", "MODEL_NOT_TRAINED") from exc
    path = Path(config.get("storage_path", ""))
    if not path.is_file():
        raise TrainingUnavailable("Uploaded dataset file is missing")
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    mapping: dict[str, str] = config.get("feature_mapping", {})
    target = config.get("target_label")
    needed = set(mapping.values()) | {target, groups or time_column}
    if not mapping or not target or not needed.issubset(frame.columns):
        raise TrainingUnavailable("Configured feature, label, or split column mapping is incomplete")
    numeric = frame[list(mapping.values())].apply(pd.to_numeric, errors="coerce")
    labels = frame[target].astype(str).str.strip()
    valid = labels.ne("") & numeric.notna().all(axis=1)
    if not valid.all():
        raise TrainingUnavailable("Dataset contains missing labels or non-numeric/missing features; review the quality report")
    y = labels
    if y.nunique() < 2 or y.value_counts().min() < 3:
        raise TrainingUnavailable("At least two label classes with enough independent examples are required")
    if groups:
        group_values = frame[groups].astype(str)
        if group_values.nunique() < 5:
            raise TrainingUnavailable("At least five independent patient groups are required for train/test/validation splits")
        first = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=41)
        train_val_idx, test_idx = next(first.split(numeric, y, groups=group_values))
        second = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42)
        train_local, val_local = next(second.split(numeric.iloc[train_val_idx], y.iloc[train_val_idx], groups=group_values.iloc[train_val_idx]))
        train_idx, val_idx = train_val_idx[train_local], train_val_idx[val_local]
        split_type = "patient_grouped_60_20_20"
        split_metadata = {"type": split_type, "patient_group_column": groups, "seed": 41}
    else:
        parsed = pd.to_datetime(frame[time_column], errors="coerce", utc=True)
        if parsed.isna().any():
            raise TrainingUnavailable("Temporal split column contains invalid timestamps")
        order = parsed.sort_values().index.to_numpy()
        n = len(order)
        train_idx, val_idx, test_idx = order[:int(n * .6)], order[int(n * .6):int(n * .8)], order[int(n * .8):]
        split_type = "temporal_60_20_20"
        split_metadata = {"type": split_type, "time_column": time_column, "cutoffs": [str(parsed.loc[val_idx[0]]) if len(val_idx) else None, str(parsed.loc[test_idx[0]]) if len(test_idx) else None]}
    if min(len(train_idx), len(val_idx), len(test_idx)) == 0:
        raise TrainingUnavailable("Dataset is too small for independent train, validation, and test splits")
    estimator = LogisticRegression(max_iter=1000, class_weight="balanced") if algorithm == "logistic_regression" else RandomForestClassifier(n_estimators=200, random_state=42, class_weight="balanced")
    pipeline = make_pipeline(SimpleImputer(strategy="median"), *( [StandardScaler()] if algorithm == "logistic_regression" else [] ), estimator)
    pipeline.fit(numeric.iloc[train_idx], y.iloc[train_idx])
    # Validation partition is preserved separately; test metrics are reported once on held-out test rows.
    x_test, y_test = numeric.iloc[test_idx], y.iloc[test_idx]
    predicted = pipeline.predict(x_test)
    labels_order = list(pipeline.classes_)
    proba = pipeline.predict_proba(x_test)
    binary = len(labels_order) == 2
    brier = float(brier_score_loss((y_test == labels_order[1]).astype(int), proba[:, 1])) if binary and y_test.nunique() == 2 else None
    metrics = {"accuracy": float(accuracy_score(y_test, predicted)),
               "precision_macro": float(precision_score(y_test, predicted, average="macro", zero_division=0)),
               "recall_macro": float(recall_score(y_test, predicted, average="macro", zero_division=0)),
               "f1_macro": float(f1_score(y_test, predicted, average="macro", zero_division=0)),
               "confusion_matrix": confusion_matrix(y_test, predicted, labels=labels_order).tolist(),
               "class_labels": labels_order,
               "roc_auc": float(roc_auc_score(y_test, proba[:, 1])) if binary and y_test.nunique() == 2 else None,
               "pr_auc": float(average_precision_score((y_test == labels_order[1]).astype(int), proba[:, 1])) if binary and y_test.nunique() == 2 else None,
               "brier_score": brier,
               "calibration_assessment": "Brier score from held-out test predictions; probabilities not recalibrated" if brier is not None else "not_calculated_insufficient_binary_test_support"}
    subgroup_col = config.get("subgroup_column")
    if subgroup_col and subgroup_col in frame.columns:
        groups_for_eval = frame.iloc[test_idx][subgroup_col].astype(str).to_numpy()
        metrics["subgroup_evaluation"] = {group: {"n": int(sum(groups_for_eval == group)), "accuracy": float(accuracy_score(y_test.to_numpy()[groups_for_eval == group], predicted[groups_for_eval == group])) if sum(groups_for_eval == group) >= 5 else None, "status": "available" if sum(groups_for_eval == group) >= 5 else "INSUFFICIENT_GROUP_SIZE"} for group in sorted(set(groups_for_eval))}
    else:
        metrics["subgroup_evaluation"] = {"status": "NOT_CONFIGURED"}
    output_dir = Path(get_settings().data_directory).expanduser().resolve() / "models"
    output_dir.mkdir(parents=True, exist_ok=True)
    version = ModelVersion(dataset_version_id=dataset.id, algorithm=algorithm, version="1", status="trained",
                           metadata_json={"feature_mapping": mapping, "target_label": target, "feature_version": "1.0", "split": split_metadata, "training_row_indices": [int(x) for x in train_idx], "evaluation_gates": config.get("evaluation_gates", {})})
    db.add(version)
    db.flush()
    artifact = output_dir / f"{version.id}.joblib"
    joblib.dump(pipeline, artifact)
    version.artifact_path = str(artifact)
    db.add(ModelEvaluation(model_version_id=version.id, metrics=metrics, split_config=split_metadata))
    db.commit()
    return {"status": "TRAINED", "model_version_id": str(version.id), "algorithm": algorithm, "metrics": metrics, "validation_rows_reserved": len(val_idx), "split": split_metadata}
