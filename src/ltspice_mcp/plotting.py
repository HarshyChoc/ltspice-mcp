"""Plot rendering helpers."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

from matplotlib import pyplot as plt

from .errors import ValidationError
from .parsing import _load_pyltspice


def render_plot(
    raw_path: Path,
    traces: list[str],
    output_path: Path,
    *,
    x_trace: str | None = None,
    step_index: int = 0,
    dpi: int = 150,
) -> tuple[str, int]:
    raw_reader_cls = _load_pyltspice()
    raw = raw_reader_cls(str(raw_path))
    trace_names = list(raw.get_trace_names())
    if not trace_names:
        raise ValidationError("RAW file has no traces.")
    resolved_x = x_trace or (
        "time"
        if "time" in trace_names
        else "frequency"
        if "frequency" in trace_names
        else trace_names[0]
    )
    if resolved_x not in trace_names:
        raise ValidationError("Requested x_trace does not exist.", details={"x_trace": resolved_x})
    selected = traces or [name for name in trace_names if name != resolved_x]
    if not selected:
        raise ValidationError("No y traces available to plot.")

    x_values = raw.get_wave(resolved_x, step_index)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    plt.figure(figsize=(10, 6), dpi=dpi)
    for trace_name in selected:
        if trace_name not in trace_names:
            raise ValidationError("Requested trace does not exist.", details={"trace": trace_name})
        y_values = raw.get_wave(trace_name, step_index)
        plt.plot(x_values, y_values, label=trace_name)
    plt.xlabel(resolved_x)
    plt.ylabel("value")
    plt.title(raw_path.name)
    plt.legend(loc="best")
    plt.tight_layout()
    plt.savefig(output_path)
    plt.close()
    return resolved_x, step_index
