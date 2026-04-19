"""GUI adapter interface."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import GuiResult, InstallationStatus


class GuiAdapter(ABC):
    @abstractmethod
    def installation_status(self) -> InstallationStatus:
        raise NotImplementedError

    @abstractmethod
    def open_document(self, workspace_id: str, path_value: str) -> GuiResult:
        raise NotImplementedError

    @abstractmethod
    def run_active_document(self, workspace_id: str) -> GuiResult:
        raise NotImplementedError

    @abstractmethod
    def export_active_netlist(self, workspace_id: str, target_name: str) -> GuiResult:
        raise NotImplementedError

    @abstractmethod
    def capture_plot(self, workspace_id: str, label: str | None = None) -> GuiResult:
        raise NotImplementedError
