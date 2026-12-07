"""Source-preserving patient laboratory observation."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class LabResult(Base):
    __tablename__ = "lab_results"
    __table_args__ = (Index("ix_lab_results_patient_observed", "patient_id", "observed_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    test_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    test_value: Mapped[Decimal] = mapped_column(Numeric(14, 5), nullable=False)
    unit: Mapped[str] = mapped_column(String(40), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(200), nullable=False)
    original_test_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    original_value: Mapped[str | None] = mapped_column(String(100), nullable=True)
    original_unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    original_observed_at: Mapped[str | None] = mapped_column(String(100), nullable=True)
    data_source_id: Mapped[UUID | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True, index=True)
    ingestion_batch_id: Mapped[UUID | None] = mapped_column(ForeignKey("ingestion_batches.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    patient: Mapped["Patient"] = relationship(back_populates="lab_results")
    data_source: Mapped["DataSource | None"] = relationship(back_populates="lab_results")
    ingestion_batch: Mapped["IngestionBatch | None"] = relationship(back_populates="lab_results")
