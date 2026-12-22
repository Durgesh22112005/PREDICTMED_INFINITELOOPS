"""SHAP explanations bound to persisted model and feature versions."""

from pathlib import Path

import pandas as pd
from hashlib import sha256
from app.services.dataset_validation import DatasetValidationError, managed_dataset_path, managed_model_path
from sqlalchemy.orm import Session

from app.models.intelligence import DatasetVersion, ModelVersion, Prediction, PredictionEvidence


class ExplanationUnavailable(ValueError):
    pass


def _inputs(db: Session, model: ModelVersion):
    try:
        import joblib
        import shap
    except ImportError as exc:
        raise ExplanationUnavailable("SHAP, joblib, or a compatible model runtime is unavailable") from exc
    dataset = db.get(DatasetVersion, model.dataset_version_id) if model.dataset_version_id else None
    if dataset is None or not model.artifact_path or not Path(model.artifact_path).is_file():
        raise ExplanationUnavailable("Trained model artifact or source dataset is unavailable")
    mapping = model.metadata_json.get("feature_mapping", {})
    indices = model.metadata_json.get("training_row_indices", [])
    if not mapping or not indices:
        raise ExplanationUnavailable("Model has no stored training background for SHAP")
    try:
        source = managed_dataset_path(dataset.config)
        artifact = managed_model_path(model.artifact_path)
        if model.metadata_json.get("source_sha256") and sha256(source.read_bytes()).hexdigest() != model.metadata_json["source_sha256"]:
            raise ExplanationUnavailable("Dataset changed since training; reimport and retrain before explaining")
        frame = pd.read_csv(source, dtype=str, keep_default_na=False)
        features = frame[list(mapping.values())].apply(pd.to_numeric, errors="coerce")
        background = features.iloc[indices].dropna().head(100)
        if background.empty:
            raise ExplanationUnavailable("No valid training background rows are available")
        pipeline = joblib.load(artifact)
        columns = list(mapping.values())
        explainer = shap.Explainer(lambda values: pipeline.predict_proba(pd.DataFrame(values, columns=columns)), background.to_numpy(), feature_names=columns)
        return shap, explainer, features, background, columns, mapping, pipeline
    except (OSError, KeyError, ValueError, IndexError) as exc:
        if isinstance(exc, ExplanationUnavailable):
            raise
        raise ExplanationUnavailable("Unable to construct a compatible SHAP explainer") from exc


def explain_prediction(db: Session, prediction: Prediction) -> dict:
    model = db.get(ModelVersion, prediction.model_version_id) if prediction.model_version_id else None
    if model is None or model.status != "trained":
        raise ExplanationUnavailable("No compatible trained model is associated with this prediction")
    shap, explainer, _, _, columns, mapping, pipeline = _inputs(db, model)
    evidence = list(db.query(PredictionEvidence).filter(PredictionEvidence.prediction_id == prediction.id))
    values = {item.feature_name: item.feature_value for item in evidence}
    refs = {item.feature_name: item.source_lab_ids for item in evidence}
    if any(feature not in values or values[feature] is None for feature in mapping):
        raise ExplanationUnavailable("Required patient features are unavailable for explanation")
    row = pd.DataFrame([{column: values[feature] for feature, column in mapping.items()}], columns=columns)
    try:
        explanation = explainer(row.to_numpy(), max_evals=2 * len(columns) + 1)
    except Exception as exc:
        raise ExplanationUnavailable("Installed SHAP runtime cannot explain this model") from exc
    raw = explanation.values
    classes = [str(x) for x in pipeline.classes_]
    by_class = {}
    for class_index, label in enumerate(classes):
        contributions = raw[0, :, class_index] if getattr(raw, "ndim", 0) == 3 else raw[0]
        by_class[label] = [{"feature": feature, "value": float(values[feature]), "contribution": float(contribution), "direction": "positive" if contribution > 0 else "negative" if contribution < 0 else "neutral", "source_lab_ids": refs.get(feature, [])} for feature, contribution in zip(mapping, contributions)]
    return {"status": "AVAILABLE", "method": "SHAP", "model_version_id": str(model.id), "feature_version": model.metadata_json.get("feature_version"), "class_contributions": by_class}


def global_importance(db: Session, model: ModelVersion) -> dict:
    shap, explainer, features, _, columns, mapping, _ = _inputs(db, model)
    training_indices = model.metadata_json.get("training_row_indices", [])[:25]
    sample = features.iloc[training_indices].dropna()
    if sample.empty:
        raise ExplanationUnavailable("No valid training rows are available for global explanation")
    try:
        explanation = explainer(sample.to_numpy(), max_evals=2 * len(columns) + 1)
    except Exception as exc:
        raise ExplanationUnavailable("Installed SHAP runtime cannot explain this model") from exc
    raw = explanation.values
    if getattr(raw, "ndim", 0) == 3:
        importance = abs(raw).mean(axis=(0, 2))
    else:
        importance = abs(raw).mean(axis=0)
    reverse = {column: feature for feature, column in mapping.items()}
    return {"status": "AVAILABLE", "method": "SHAP", "model_version_id": str(model.id), "feature_version": model.metadata_json.get("feature_version"), "feature_importance": [{"feature": reverse.get(column, column), "mean_absolute_contribution": float(value)} for column, value in zip(columns, importance)]}
