"""One explicitly reviewed model for patient inference."""
from sqlalchemy.orm import Session
from app.services.dataset_validation import DatasetValidationError, managed_model_path, managed_dataset_path
from app.models.intelligence import ModelDeployment, ModelVersion, DatasetVersion
from app.models.enums import UserRole
from app.models.user import User
from app.services.intelligence import FEATURE_VERSION

def approved_model(db: Session):
    deployment = db.get(ModelDeployment, "patient_prediction")
    if not deployment:
        return None
    reviewer = db.get(User, deployment.approved_by)
    model = db.get(ModelVersion, deployment.model_version_id)
    dataset = db.get(DatasetVersion, model.dataset_version_id) if model else None
    if not reviewer or not reviewer.is_active or reviewer.role != UserRole.CLINICAL_REVIEWER:
        return None
    if not model or not model.artifact_path or not model.metadata_json.get("feature_mapping") or model.status != "trained" or model.metadata_json.get("feature_version") != FEATURE_VERSION:
        return None
    if not dataset or dataset.status != "configured" or dataset.label_verification_status != "verified" or not dataset.label_definition or not dataset.horizon_days:
        return None
    try:
        managed_model_path(model.artifact_path)
        managed_dataset_path(dataset.config)
    except (DatasetValidationError, OSError):
        return None
    return model
