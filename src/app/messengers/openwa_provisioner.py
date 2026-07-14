from dataclasses import dataclass, field
from typing import Literal, Mapping, Protocol


OpenWaInstancePhase = Literal[
    "provisioning",
    "ready",
    "stopped",
    "restarting",
    "deleting",
    "failed",
]


@dataclass(frozen=True)
class OpenWaInstanceSpec:
    """Provider-neutral description of one isolated OpenWA runtime."""

    instance_id: str
    session_id: str
    api_key: str
    webhook_url: str | None = None
    labels: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class OpenWaInstanceRef:
    """Stable coordinates returned after provisioning has been accepted."""

    instance_id: str
    base_url: str
    phase: OpenWaInstancePhase


@dataclass(frozen=True)
class OpenWaInstanceStatus:
    instance_id: str
    phase: OpenWaInstancePhase
    base_url: str | None = None
    last_error: str | None = None


class OpenWaProvisionerError(Exception):
    """Base error raised by OpenWA infrastructure provisioners."""


class OpenWaInstanceNotFoundError(OpenWaProvisionerError):
    pass


class OpenWaProvisioningConflictError(OpenWaProvisionerError):
    pass


class OpenWaProvisioner(Protocol):
    """Manage isolated OpenWA runtimes without exposing an orchestrator API.

    Implementations may use an in-memory fake, Docker Engine, Kubernetes, or
    another runtime. They must not write application database records directly.
    """

    def provision_instance(self, *, spec: OpenWaInstanceSpec) -> OpenWaInstanceRef:
        """Create or return an instance identified by ``spec.instance_id``.

        Repeating the call with an identical spec must be safe. A conflicting
        spec for an existing instance should raise
        ``OpenWaProvisioningConflictError``.
        """
        ...

    def get_instance_status(self, *, instance_id: str) -> OpenWaInstanceStatus:
        """Read infrastructure readiness without changing the instance."""
        ...

    def start_instance(self, *, instance_id: str) -> OpenWaInstanceStatus:
        """Start a previously stopped instance while preserving session data."""
        ...

    def stop_instance(self, *, instance_id: str) -> OpenWaInstanceStatus:
        """Stop the runtime while preserving its persistent session data."""
        ...

    def restart_instance(self, *, instance_id: str) -> OpenWaInstanceStatus:
        """Restart the runtime without deleting its persistent session data."""
        ...

    def delete_instance(
        self,
        *,
        instance_id: str,
        delete_session_data: bool = False,
    ) -> None:
        """Delete runtime resources, optionally deleting session data too.

        Repeating deletion for an already absent instance must be safe.
        """
        ...
