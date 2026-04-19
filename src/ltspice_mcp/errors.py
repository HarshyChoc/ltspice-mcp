"""Shared error types for LTspice MCP."""

from __future__ import annotations

from typing import Any


class LTSpiceMCPError(RuntimeError):
    """Base error with optional structured details."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details = details or {}


class ConfigurationError(LTSpiceMCPError):
    """Raised when server configuration is invalid."""


class ValidationError(LTSpiceMCPError):
    """Raised when user input is invalid."""


class UnsupportedFeatureError(LTSpiceMCPError):
    """Raised when a requested feature is not available on this backend."""


class ToolExecutionError(LTSpiceMCPError):
    """Raised when a subprocess or external tool fails."""
