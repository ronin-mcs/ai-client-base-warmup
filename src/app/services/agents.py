import logging

from app.db_adapters.agents import AgentDbAdapter
from app.models import Agent


logger = logging.getLogger(__name__)


class AgentNotFoundError(Exception):
    pass


class AgentInUseError(Exception):
    pass


class EmptyAgentNameError(Exception):
    pass


def _normalize_text(value: str | None) -> str | None:
    if value is None:
        return None

    normalized = value.strip()
    return normalized or None


def _normalize_name(name: str) -> str:
    normalized = name.strip()
    if not normalized:
        raise EmptyAgentNameError("Agent name cannot be empty")
    return normalized


def create_agent(
    *,
    name: str,
    tone: str | None,
    description: str | None,
    client_approach: str | None,
    db_adapter: AgentDbAdapter,
) -> Agent:
    agent = db_adapter.create_agent(
        name=_normalize_name(name),
        tone=_normalize_text(tone),
        description=_normalize_text(description),
        client_approach=_normalize_text(client_approach),
    )
    logger.info("agent_created agent_id=%s", agent.id)
    return agent


def list_agents(*, db_adapter: AgentDbAdapter) -> list[Agent]:
    return db_adapter.list_agents()


def get_agent(*, agent_id: int, db_adapter: AgentDbAdapter) -> Agent:
    agent = db_adapter.get_agent(agent_id)
    if agent is None:
        raise AgentNotFoundError("Agent not found")
    return agent


def update_agent(
    *,
    agent_id: int,
    fields: dict,
    db_adapter: AgentDbAdapter,
) -> Agent:
    agent = db_adapter.get_agent(agent_id)
    if agent is None:
        raise AgentNotFoundError("Agent not found")

    normalized_fields = dict(fields)
    if "name" in normalized_fields and normalized_fields["name"] is not None:
        normalized_fields["name"] = _normalize_name(normalized_fields["name"])

    for field_name in ("tone", "description", "client_approach"):
        if field_name in normalized_fields:
            normalized_fields[field_name] = _normalize_text(normalized_fields[field_name])

    updated_agent = db_adapter.update_agent(agent, normalized_fields)
    logger.info("agent_updated agent_id=%s fields=%s", agent_id, sorted(fields.keys()))
    return updated_agent


def delete_agent(*, agent_id: int, db_adapter: AgentDbAdapter) -> None:
    agent = db_adapter.get_agent(agent_id)
    if agent is None:
        raise AgentNotFoundError("Agent not found")

    if db_adapter.has_warmups(agent_id):
        logger.info("agent_delete_blocked agent_id=%s reason=has_warmups", agent_id)
        raise AgentInUseError("Cannot delete agent while it is used in warmups")

    db_adapter.delete_agent(agent)
    logger.info("agent_deleted agent_id=%s", agent_id)
