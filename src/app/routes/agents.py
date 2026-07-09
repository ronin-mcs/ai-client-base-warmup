from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.db_adapters.agents import AgentDbAdapter
from app.models import Agent
from app.services.agents import (
    AgentInUseError,
    AgentNotFoundError,
    EmptyAgentNameError,
    create_agent as create_agent_service,
    delete_agent as delete_agent_service,
    get_agent as get_agent_service,
    list_agents as list_agents_service,
    update_agent as update_agent_service,
)


router = APIRouter(prefix="/agents", tags=["Agents"])
DbSession = Annotated[Session, Depends(get_db)]


class AgentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    tone: str | None = None
    description: str | None = None
    client_approach: str | None = None


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    tone: str | None = None
    description: str | None = None
    client_approach: str | None = None


class AgentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    tone: str | None
    description: str | None
    client_approach: str | None


@router.post("", response_model=AgentRead, status_code=status.HTTP_201_CREATED)
async def create_agent(payload: AgentCreate, db: DbSession) -> Agent:
    try:
        return create_agent_service(
            name=payload.name,
            tone=payload.tone,
            description=payload.description,
            client_approach=payload.client_approach,
            db_adapter=AgentDbAdapter(db),
        )
    except EmptyAgentNameError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Agent name cannot be empty",
        ) from exc


@router.get("", response_model=list[AgentRead])
async def list_agents(db: DbSession) -> list[Agent]:
    return list_agents_service(db_adapter=AgentDbAdapter(db))


@router.get("/{agent_id}", response_model=AgentRead)
async def get_agent(agent_id: Annotated[int, Path(gt=0)], db: DbSession) -> Agent:
    try:
        return get_agent_service(agent_id=agent_id, db_adapter=AgentDbAdapter(db))
    except AgentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found",
        ) from exc


@router.patch("/{agent_id}", response_model=AgentRead)
async def update_agent(
    agent_id: Annotated[int, Path(gt=0)],
    payload: AgentUpdate,
    db: DbSession,
) -> Agent:
    update_data = payload.model_dump(exclude_unset=True)
    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No fields to update",
        )

    try:
        return update_agent_service(
            agent_id=agent_id,
            fields=update_data,
            db_adapter=AgentDbAdapter(db),
        )
    except AgentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found",
        ) from exc
    except EmptyAgentNameError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Agent name cannot be empty",
        ) from exc


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(agent_id: Annotated[int, Path(gt=0)], db: DbSession) -> None:
    try:
        delete_agent_service(agent_id=agent_id, db_adapter=AgentDbAdapter(db))
    except AgentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found",
        ) from exc
    except AgentInUseError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete agent while it is used in warmups",
        ) from exc
