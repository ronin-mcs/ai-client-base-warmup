from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import LlmModel, LlmProvider


@dataclass(frozen=True)
class DefaultLlmModelConfig:
    provider: LlmProvider
    model: LlmModel


class LlmDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_default_model_config(self) -> DefaultLlmModelConfig | None:
        row = self.db.execute(
            select(LlmProvider, LlmModel)
            .join(LlmModel, LlmModel.provider_id == LlmProvider.id)
            .where(
                LlmProvider.is_active.is_(True),
                LlmModel.is_default.is_(True),
            )
            .order_by(LlmModel.id)
            .limit(1)
        ).first()
        if row is None:
            return None

        provider, model = row
        return DefaultLlmModelConfig(
            provider=provider,
            model=model,
        )
