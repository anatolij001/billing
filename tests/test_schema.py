"""Схема: индексы под выборку периода (миграция 0005)."""

from sqlmodel import SQLModel


def test_period_indexes_declared():
    indexes = {index.name for index in SQLModel.metadata.tables["accruals"].indexes}
    assert "ix_accruals_object_period" in indexes
    assert "ix_accruals_service_period" in indexes
