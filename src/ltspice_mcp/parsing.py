"""Parsing helpers for LTspice logs, RAW files, and schematics."""

from __future__ import annotations

import csv
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import ToolExecutionError, ValidationError
from .io_utils import read_text_auto, write_text
from .models import (
    MeasurementSummary,
    PatchOperation,
    PatchResult,
    SchematicDirective,
    SchematicSummary,
    SchematicSymbol,
    TraceSummary,
)

INCLUDE_RE = re.compile(r"^\s*\.(include|lib)\s+(.+?)\s*$", re.IGNORECASE)
PARAM_RE = re.compile(r"\.param\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)", re.IGNORECASE)


def parse_log(log_path: Path) -> tuple[list[str], list[str], list[MeasurementSummary]]:
    if not log_path.exists():
        return [], [], []
    lines = [line.strip() for line in read_text_auto(log_path).splitlines() if line.strip()]
    errors: list[str] = []
    warnings: list[str] = []
    measures: list[MeasurementSummary] = []
    skip_prefixes = ("circuit:", "start time:", "elapsed time:", "total elapsed time:", "solver:")
    for line in lines:
        lower = line.lower()
        if lower.startswith(skip_prefixes):
            continue
        if "fatal error:" in lower or lower.startswith("error:"):
            errors.append(line)
            continue
        if "warning:" in lower:
            warnings.append(line)
            continue
        if re.match(r"^[A-Za-z0-9_.$-]+\s*[:=]", line):
            name, value = re.split(r"\s*[:=]\s*", line, maxsplit=1)
            if name.lower() not in {
                "title",
                "date",
                "plotname",
                "flags",
                "variables",
                "no. points",
            }:
                measures.append(MeasurementSummary(name=name.strip(), value=value.strip()))
    return errors, warnings, measures


def _load_pyltspice() -> Any:
    try:
        from PyLTSpice import RawRead

        return RawRead
    except Exception as exc:  # pragma: no cover - depends on local install
        raise ToolExecutionError(
            "PyLTSpice is required for RAW parsing.", details={"error": str(exc)}
        ) from exc


def _float_or_none(value: Any) -> float | None:
    try:
        if value is None:
            return None
        if hasattr(value, "real"):
            value = value.real
        number = float(value)
        if math.isfinite(number):
            return number
    except Exception:
        return None
    return None


def summarize_raw(raw_path: Path) -> tuple[list[str], list[TraceSummary]]:
    if not raw_path.exists():
        return [], []
    raw_reader_cls = _load_pyltspice()
    raw = raw_reader_cls(str(raw_path))
    trace_names = list(raw.get_trace_names())
    axis_name = (
        "time" if "time" in trace_names else "frequency" if "frequency" in trace_names else None
    )
    steps = [str(step) for step in raw.get_steps()] if hasattr(raw, "get_steps") else []
    summaries: list[TraceSummary] = []
    for trace_name in trace_names:
        sample = raw.get_wave(trace_name, 0)
        values = [number for number in (_float_or_none(v) for v in sample) if number is not None]
        minimum = min(values) if values else None
        maximum = max(values) if values else None
        summaries.append(
            TraceSummary(
                name=trace_name,
                axis_name=axis_name,
                points=len(sample),
                step_count=max(len(steps), 1),
                minimum=minimum,
                maximum=maximum,
            )
        )
    return steps, summaries


def export_trace_data(
    raw_path: Path, traces: list[str], format_name: str, destination: Path
) -> None:
    raw_reader_cls = _load_pyltspice()
    raw = raw_reader_cls(str(raw_path))
    trace_names = list(raw.get_trace_names())
    axis_name = (
        "time"
        if "time" in trace_names
        else "frequency"
        if "frequency" in trace_names
        else trace_names[0]
    )
    if axis_name not in trace_names:
        raise ValidationError(
            "Could not determine axis trace.", details={"trace_names": trace_names}
        )
    steps = list(raw.get_steps()) if hasattr(raw, "get_steps") else [0]
    selected = traces or [name for name in trace_names if name != axis_name]
    for trace_name in selected:
        if trace_name not in trace_names:
            raise ValidationError("Unknown trace requested.", details={"trace": trace_name})

    destination.parent.mkdir(parents=True, exist_ok=True)
    if format_name == "csv":
        with destination.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["step", axis_name, *selected])
            for step_index, _ in enumerate(steps):
                axis_values = raw.get_wave(axis_name, step_index)
                trace_values = [raw.get_wave(name, step_index) for name in selected]
                for idx, axis_value in enumerate(axis_values):
                    row = [step_index, axis_value, *[values[idx] for values in trace_values]]
                    writer.writerow(row)
        return
    if format_name == "json":
        payload = []
        for step_index, _ in enumerate(steps):
            axis_values = [_float_or_none(value) for value in raw.get_wave(axis_name, step_index)]
            trace_payload = {
                name: [_float_or_none(value) for value in raw.get_wave(name, step_index)]
                for name in selected
            }
            payload.append(
                {
                    "step_index": step_index,
                    "axis_name": axis_name,
                    "points": len(axis_values),
                    "traces": {axis_name: axis_values, **trace_payload},
                }
            )
        destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return
    raise ValidationError("format must be csv or json.", details={"format": format_name})


@dataclass(slots=True)
class ParsedSchematic:
    lines: list[str]
    symbols: list[SchematicSymbol]
    directives: list[SchematicDirective]
    includes: list[str]
    net_labels: list[str]


def _parse_text_line(line: str) -> tuple[str, str] | None:
    if not line.startswith("TEXT "):
        return None
    payload = line.split(" ", 5)
    if len(payload) < 6:
        return None
    text = payload[5]
    if text.startswith("!"):
        return ("directive", text[1:])
    if text.startswith(";"):
        return ("comment", text[1:])
    return ("text", text)


def parse_schematic_text(content: str) -> ParsedSchematic:
    lines = content.splitlines()
    symbols: list[SchematicSymbol] = []
    directives: list[SchematicDirective] = []
    includes: list[str] = []
    net_labels: list[str] = []
    current_symbol: SchematicSymbol | None = None

    for index, line in enumerate(lines, start=1):
        if line.startswith("SYMBOL "):
            parts = line.split()
            symbol_name = parts[1] if len(parts) > 1 else "unknown"
            x = int(parts[2]) if len(parts) > 2 and parts[2].lstrip("-").isdigit() else 0
            y = int(parts[3]) if len(parts) > 3 and parts[3].lstrip("-").isdigit() else 0
            rotation = parts[4] if len(parts) > 4 else None
            current_symbol = SchematicSymbol(
                symbol=symbol_name,
                position=(x, y),
                rotation=rotation,
            )
            symbols.append(current_symbol)
            continue
        if line.startswith("SYMATTR ") and current_symbol is not None:
            _, key, *rest = line.split(" ")
            value = " ".join(rest).strip()
            if key == "InstName":
                current_symbol.inst_name = value
            elif key == "Value":
                current_symbol.value = value
            continue
        if line.startswith("FLAG "):
            parts = line.split()
            if len(parts) >= 4:
                net_labels.append(parts[3])
            continue
        parsed_text = _parse_text_line(line)
        if parsed_text:
            kind, text = parsed_text
            directives.append(SchematicDirective(kind=kind, text=text, line_number=index))
            include_match = INCLUDE_RE.match(text)
            if include_match:
                includes.append(_strip_quotes(include_match.group(2)))

    return ParsedSchematic(
        lines=lines,
        symbols=symbols,
        directives=directives,
        includes=includes,
        net_labels=net_labels,
    )


def parse_schematic_file(
    workspace_id: str, schematic_path: str, absolute_path: Path
) -> SchematicSummary:
    parsed = parse_schematic_text(read_text_auto(absolute_path))
    return SchematicSummary(
        workspace_id=workspace_id,
        schematic_path=schematic_path,
        symbols=parsed.symbols,
        directives=parsed.directives,
        includes=parsed.includes,
        net_labels=parsed.net_labels,
    )


def _strip_quotes(value: str) -> str:
    stripped = value.strip()
    if stripped.startswith('"') and stripped.endswith('"'):
        return stripped[1:-1]
    return stripped


def _render_text_line(original: str, text: str) -> str:
    parts = original.split(" ", 5)
    if len(parts) < 6:
        return original
    return " ".join(parts[:5] + [text])


def apply_patch_operations(
    workspace_id: str,
    schematic_path: str,
    absolute_path: Path,
    operations: list[PatchOperation],
) -> PatchResult:
    lines = read_text_auto(absolute_path).splitlines()
    applied: list[str] = []

    def find_symbol(inst_name: str) -> int:
        current_inst = None
        for index, line in enumerate(lines):
            if line.startswith("SYMBOL "):
                current_inst = None
            elif line.startswith("SYMATTR InstName "):
                current_inst = line.removeprefix("SYMATTR InstName ").strip()
            elif line.startswith("SYMATTR Value ") and current_inst == inst_name:
                return index
        raise ValidationError("Component not found in schematic.", details={"inst_name": inst_name})

    for operation in operations:
        if operation.type == "update_component_value":
            if not operation.inst_name or operation.value is None:
                raise ValidationError("update_component_value requires inst_name and value.")
            index = find_symbol(operation.inst_name)
            lines[index] = f"SYMATTR Value {operation.value}"
            applied.append(f"updated component {operation.inst_name}")
            continue

        if operation.type == "update_parameter":
            if not operation.name or operation.value is None:
                raise ValidationError("update_parameter requires name and value.")
            updated = False
            for index, line in enumerate(lines):
                parsed_text = _parse_text_line(line)
                if not parsed_text or parsed_text[0] != "directive":
                    continue
                match = PARAM_RE.search(parsed_text[1])
                if match and match.group(1) == operation.name:
                    lines[index] = _render_text_line(
                        line, f"!.param {operation.name}={operation.value}"
                    )
                    updated = True
                    break
            if not updated:
                lines.append(f"TEXT 0 0 Left 2 !.param {operation.name}={operation.value}")
            applied.append(f"updated parameter {operation.name}")
            continue

        if operation.type == "add_directive":
            if not operation.text:
                raise ValidationError("add_directive requires text.")
            directive = operation.text if operation.text.startswith(".") else f".{operation.text}"
            lines.append(f"TEXT 0 0 Left 2 !{directive}")
            applied.append(f"added directive {directive}")
            continue

        if operation.type == "remove_directive":
            if not operation.text:
                raise ValidationError("remove_directive requires text.")
            needle = operation.text.lstrip("!.")
            before = len(lines)
            lines = [
                line
                for line in lines
                if not (
                    (parsed := _parse_text_line(line))
                    and parsed[0] == "directive"
                    and parsed[1].lstrip(".") == needle
                )
            ]
            if len(lines) == before:
                raise ValidationError("Directive not found.", details={"text": operation.text})
            applied.append(f"removed directive {operation.text}")
            continue

        if operation.type == "add_include":
            if not operation.path:
                raise ValidationError("add_include requires path.")
            lines.append(f'TEXT 0 0 Left 2 !.include "{operation.path}"')
            applied.append(f"added include {operation.path}")
            continue

        if operation.type == "remove_include":
            if not operation.path:
                raise ValidationError("remove_include requires path.")
            target = operation.path
            before = len(lines)
            lines = [
                line
                for line in lines
                if not (
                    (parsed := _parse_text_line(line))
                    and parsed[0] == "directive"
                    and (match := INCLUDE_RE.match(parsed[1]))
                    and _strip_quotes(match.group(2)) == target
                )
            ]
            if len(lines) == before:
                raise ValidationError("Include directive not found.", details={"path": target})
            applied.append(f"removed include {target}")
            continue

        if operation.type == "change_visible_text":
            if not operation.old_text or operation.new_text is None:
                raise ValidationError("change_visible_text requires old_text and new_text.")
            updated = False
            for index, line in enumerate(lines):
                parsed_text = _parse_text_line(line)
                if not parsed_text or parsed_text[0] == "directive":
                    continue
                if operation.old_text in parsed_text[1]:
                    replacement = parsed_text[1].replace(operation.old_text, operation.new_text, 1)
                    prefix = ";" if parsed_text[0] == "comment" else ""
                    lines[index] = _render_text_line(line, f"{prefix}{replacement}")
                    updated = True
                    break
            if not updated:
                raise ValidationError(
                    "Visible text not found.", details={"old_text": operation.old_text}
                )
            applied.append(f"changed visible text {operation.old_text}")
            continue

        raise ValidationError("Unsupported patch operation.", details={"type": operation.type})

    write_text(absolute_path, "\n".join(lines))
    return PatchResult(
        workspace_id=workspace_id,
        schematic_path=schematic_path,
        applied_operations=applied,
    )
