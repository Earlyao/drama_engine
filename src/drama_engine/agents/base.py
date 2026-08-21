"""Base agent protocols and shared errors."""

from __future__ import annotations

from typing import Protocol, TypeVar

TResult = TypeVar("TResult", covariant=True)


class Agent(Protocol[TResult]):
    """Protocol for executable agents."""

    async def run(self, *args: object, **kwargs: object) -> TResult:
        """Execute the agent."""


class AgentInputError(ValueError):
    """Raised when an agent receives invalid input."""
