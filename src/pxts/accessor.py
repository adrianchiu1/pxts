"""pxts TsAccessor — pandas DataFrame accessor registered as .ts."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from pxts.core import infer_freq, set_tz, to_dense, validate_ts  # noqa: F401
from pxts.io import write_csv as _write_csv, read_bdh as _read_bdh
from pxts.plots import tsplot as _plot
from pxts.position import posplot as _posplot
from pxts import mcm as _mcm


@pd.api.extensions.register_dataframe_accessor("ts")
class TsAccessor:
    """Accessor providing pxts methods on pandas DataFrames via df.ts.<method>().

    Registered as the 'ts' accessor. Requires a DatetimeIndex — raises
    AttributeError (pandas accessor protocol) if the index is not datetime.

    All methods delegate to the corresponding standalone functions in pxts.core
    and return new DataFrames (immutable).
    """

    def __init__(self, pandas_obj: pd.DataFrame) -> None:
        if not isinstance(pandas_obj.index, pd.DatetimeIndex):
            raise AttributeError(
                f"pxts .ts accessor requires a DatetimeIndex. "
                f"Got {type(pandas_obj.index).__name__}. "
                f"Use pd.DataFrame(..., index=pd.to_datetime(dates)) to fix."
            )
        self._obj = pandas_obj

    def set_tz(self, tz: str = "UTC") -> pd.DataFrame:
        """Normalize the DatetimeIndex timezone. See pxts.core.set_tz for details."""
        return set_tz(self._obj, tz=tz)

    def to_dense(self, freq: str | None = None, fill: str | None = None) -> pd.DataFrame:
        """Regularize a sparse DatetimeIndex to equal intervals. See pxts.core.to_dense."""
        return to_dense(self._obj, freq=freq, fill=fill)

    def infer_freq(self) -> str:
        """Infer minimum observed interval as a pandas offset alias. See pxts.core.infer_freq."""
        return infer_freq(self._obj)

    def write_csv(self, path: str | Path, *, date_format: str | None = None) -> None:
        """Write this DataFrame to CSV. See pxts.io.write_csv for details."""
        _write_csv(self._obj, path, date_format=date_format)

    def read_bdh(self, tickers, start="2000-01-01", field: str = "PX_LAST", end=None, timeout: float = 5) -> pd.DataFrame:
        """Fetch Bloomberg BDH historical data. See pxts.io.read_bdh for details."""
        return _read_bdh(tickers, start, field=field, end=end, timeout=timeout)

    def plot(
        self,
        *,
        xaxis=None,
        yaxis=None,
        yaxis2=None,
        font=None,
        dim=None,
        title=None,
        annotations=None,
        source=None,
        backend=None,
        **kwargs: Any,
    ):
        """Plot time series columns as line charts. See pxts.plots.tsplot for details."""
        return _plot(
            self._obj,
            xaxis=xaxis,
            yaxis=yaxis,
            yaxis2=yaxis2,
            font=font,
            dim=dim,
            title=title,
            annotations=annotations,
            source=source,
            backend=backend,
            **kwargs,
        )

    def posplot(
        self,
        *,
        price=None,
        position="position",
        volume=None,
        kind="line",
        layout="panes",
        trades=True,
        volume_pane=False,
        performance=False,
        xaxis=None,
        yaxis=None,
        font=None,
        dim=None,
        title=None,
        source=None,
        backend=None,
    ):
        """Plot price alongside portfolio position. See pxts.position.posplot for details."""
        return _posplot(
            self._obj,
            price=price,
            position=position,
            volume=volume,
            kind=kind,
            layout=layout,
            trades=trades,
            volume_pane=volume_pane,
            performance=performance,
            xaxis=xaxis,
            yaxis=yaxis,
            font=font,
            dim=dim,
            title=title,
            source=source,
            backend=backend,
        )

    def mcm_plot(self, **kwargs: Any):
        """Line chart in the MCM house style. See pxts.mcm.mcm_plot for details."""
        return _mcm.mcm_plot(self._obj, **kwargs)

    def mcm_ohlcplot(self, **kwargs: Any):
        """Candlestick chart in the MCM house style. See pxts.mcm.mcm_ohlcplot for details."""
        return _mcm.mcm_ohlcplot(self._obj, **kwargs)

    def mcm_barplot(self, **kwargs: Any):
        """Column / horizontal bar chart in the MCM house style. See pxts.mcm.mcm_barplot."""
        return _mcm.mcm_barplot(self._obj, **kwargs)

    def mcm_areaplot(self, **kwargs: Any):
        """Area chart in the MCM house style. See pxts.mcm.mcm_areaplot for details."""
        return _mcm.mcm_areaplot(self._obj, **kwargs)
