"""Consolidate event-driven laboratory snapshots by timestamp.

Several logger exports write a new full row whenever one sensor changes.  The
timestamp has only one-second precision, so all updates made during the same
second share a timestamp while their order in the source file still carries
meaning.  Keeping the first row therefore keeps the oldest state.  This module
builds one aligned snapshot from the last valid value of every channel.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence
from typing import cast

import numpy as np
import pandas as pd

_FLOAT32_TINY = float(np.finfo(np.float32).tiny)


@dataclass(frozen=True, slots=True)
class SnapshotMergeStats:
    """Data-quality counters produced while consolidating snapshots."""

    duplicate_timestamp_groups: int = 0
    duplicate_rows_merged: int = 0
    subnormal_values_ignored: int = 0
    incomplete_timestamp_groups_dropped: int = 0

    def as_metadata(self) -> dict[str, str]:
        """Return stable string metadata suitable for API responses."""

        return {
            "duplicate_timestamp_groups_merged": str(self.duplicate_timestamp_groups),
            "duplicate_time_rows_merged": str(self.duplicate_rows_merged),
            "subnormal_sensor_values_ignored": str(self.subnormal_values_ignored),
            "incomplete_timestamp_groups_dropped": str(self.incomplete_timestamp_groups_dropped),
        }


def merge_timestamp_snapshots(
    dataframe: pd.DataFrame,
    *,
    timestamp_column: str,
    numeric_columns: Sequence[str],
) -> tuple[pd.DataFrame, SnapshotMergeStats]:
    """Return one complete, chronologically ordered snapshot per timestamp.

    Rows within an equal-timestamp group retain their source-file order.  For
    every numeric channel we take its last non-missing value independently;
    this preserves the final state of event-driven exports even when a later
    channel update temporarily contains a missing value in another channel.

    Non-zero IEEE-754 float32 subnormal values are treated as logger sentinels.
    In particular, the laboratory exports use ``5.04467447156934e-44`` while a
    device reconnects.  Exact zero is deliberately retained because 0 °C is a
    valid measurement and zero gauge pressure may also be meaningful upstream.

    A timestamp is discarded only when at least one selected channel has no
    valid value anywhere in its group.  Values are never filled from another
    timestamp, so acquisition gaps remain real gaps in the time axis.
    """

    columns = list(dict.fromkeys(numeric_columns))
    if not columns:
        raise ValueError("Не задано ни одного числового канала для объединения")
    if timestamp_column not in dataframe.columns:
        raise ValueError(f"Не найдена колонка времени '{timestamp_column}'")

    missing_columns = [column for column in columns if column not in dataframe.columns]
    if missing_columns:
        raise ValueError("Не найдены числовые колонки: " + ", ".join(sorted(missing_columns)))

    selected = cast(pd.DataFrame, dataframe[[timestamp_column, *columns]].copy())
    if bool(selected[timestamp_column].isna().any()):
        raise ValueError("Колонка времени содержит пустые значения")

    try:
        numeric = selected[columns].astype(float)
    except (TypeError, ValueError) as exc:
        raise ValueError("Измерительные каналы должны быть числовыми") from exc

    subnormal_mask = numeric.ne(0.0) & numeric.abs().lt(_FLOAT32_TINY)
    subnormal_values_ignored = int(subnormal_mask.to_numpy(dtype=bool).sum())
    selected[columns] = numeric.mask(subnormal_mask)
    # A stable timestamp sort preserves the original file order within every
    # equal-time group.  Do not create a temporary column: arbitrary source
    # headers are legal and a reserved-looking name could otherwise collide.
    selected = selected.sort_values(by=timestamp_column, kind="mergesort")

    grouped = selected.groupby(timestamp_column, sort=False, dropna=False)
    group_sizes = grouped.size()
    duplicate_groups = int(group_sizes.gt(1).sum())
    duplicate_rows = int((group_sizes - 1).clip(lower=0).sum())

    # GroupBy.last skips missing values column-by-column.  Source order is
    # explicit above, so this is a deterministic last-valid merge rather than
    # an aggregate such as a mean/median that could smear a pressure jump.
    merged = grouped[columns].last().reset_index()
    incomplete_mask = merged[columns].isna().any(axis=1)
    incomplete_groups = int(incomplete_mask.sum())
    if incomplete_groups:
        merged = merged.loc[~incomplete_mask].copy()

    stats = SnapshotMergeStats(
        duplicate_timestamp_groups=duplicate_groups,
        duplicate_rows_merged=duplicate_rows,
        subnormal_values_ignored=subnormal_values_ignored,
        incomplete_timestamp_groups_dropped=incomplete_groups,
    )
    return merged.reset_index(drop=True), stats
