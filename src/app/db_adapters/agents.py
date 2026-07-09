from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Agent, Warmup


class AgentDbAdapter:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create_agent(
        self,
        *,
        name: str,
        tone: str | None,
        description: str | None,
        client_approach: str | None,
    ) -> Agent:
        agent = Agent(
            name=name,
            tone=tone,
            description=description,
            client_approach=client_approach,
        )
        self.db.add(agent)
        self.db.commit()
        self.db.refresh(agent)
        return agent

    def list_agents(self) -> list[Agent]:
        return list(self.db.scalars(select(Agent).order_by(Agent.id)))

    def get_agent(self, agent_id: int) -> Agent | None:
        return self.db.get(Agent, agent_id)

    def update_agent(self, agent: Agent, fields: dict) -> Agent:
        for field_name, field_value in fields.items():
            setattr(agent, field_name, field_value)

        self.db.commit()
        self.db.refresh(agent)
        return agent

    def has_warmups(self, agent_id: int) -> bool:
        warmup_id = self.db.scalar(
            select(Warmup.id).where(Warmup.agent_id == agent_id).limit(1)
        )
        return warmup_id is not None

    def delete_agent(self, agent: Agent) -> None:
        self.db.delete(agent)
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()
