"""Typed Parquet view of a published run, published next to the string Parquet.

The string Parquet stays as it is: every column a Parquet string, absent values as `""`,
and `content_hash` computed over those strings. The pipeline publishes a separate file,
`{stem}.typed.parquet`, written from the published string Parquet (decision of
2026-12-09: "Add it to published outputs"); a snapshot copies it as `data.typed.parquet`,
so the official data-dict CLI can check `number(quantity)` and enum columns against real
types and real nulls:

- `obs_value` is an exact decimal, `decimal128(38, 12)`. A decimal keeps the delivered
  digits (a float would turn `104.91` into `104.91000000000000369...` and a diff would show
  noise). Precision 38 leaves 26 integer digits; scale 12 is above the most decimals the
  live pulls delivered (8). A value that needs more scale is never rounded: the cast
  raises `TypedViewError`, and the manifest records that the typed view was not written.
- Every other column stays a string.
- An empty string becomes null in every column. The pipeline writes `""` only where the
  source gave no value (an absent attribute, a missing observation, an unused inferred
  base column); data-dict reads `""` as a value, so an enum column with `""` fails D04.
"""

from __future__ import annotations

import contextlib
import os
from decimal import Context, Decimal, Inexact, InvalidOperation
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

OBS_VALUE_TYPE = pa.decimal128(38, 12)
TYPED_COLUMNS: dict[str, Any] = {"obs_value": OBS_VALUE_TYPE}
NULLS = "empty strings written as null in every column"
OTHER_COLUMNS = "string"
WRITTEN = "written"
NOT_WRITTEN = "not_written"


_QUANTUM = Decimal(1).scaleb(-OBS_VALUE_TYPE.scale)
_CONTEXT = Context(prec=38, traps=[InvalidOperation, Inexact])


class TypedViewError(ValueError):
    """A value cannot be written exactly in the typed view."""


def _decimal(column: str, value: str) -> Decimal:
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise TypedViewError(f"{column}: {value!r} is not a decimal number") from exc
    if not number.is_finite():
        raise TypedViewError(f"{column}: {value!r} is not a finite number")
    if number.is_zero():
        return _QUANTUM * 0  # zero at the type's scale; Arrow never sees a zero's exponent
    _check_fits(column, value, number)
    # The checks guarantee at most 12 decimals and 26 integer digits, so this is exact
    # and Arrow always receives exactly OBS_VALUE_TYPE's scale and at most its precision.
    return _CONTEXT.quantize(number, _QUANTUM)


def _check_fits(column: str, value: str, number: Decimal) -> None:
    """Refuse a value OBS_VALUE_TYPE cannot hold exactly, before Arrow sees it.

    Only integer arithmetic on the digit tuple: Arrow (and Decimal arithmetic with a huge
    exponent) can abort the interpreter on values such as `1e-1000000000`, which no
    `except` can catch.
    """
    digits = number.as_tuple().digits
    exponent = number.as_tuple().exponent
    assert isinstance(exponent, int)  # finite, checked by the caller
    stripped = len(digits)
    while stripped > 1 and digits[stripped - 1] == 0:
        stripped -= 1
    trailing = len(digits) - stripped
    if exponent + trailing < -OBS_VALUE_TYPE.scale:
        raise TypedViewError(
            f"{column}: {value!r} needs more than {OBS_VALUE_TYPE.scale} decimal places"
        )
    integer_digits = exponent + len(digits)
    if integer_digits > OBS_VALUE_TYPE.precision - OBS_VALUE_TYPE.scale:
        raise TypedViewError(
            f"{column}: {value!r} has more than "
            f"{OBS_VALUE_TYPE.precision - OBS_VALUE_TYPE.scale} integer digits"
        )


def typed_table(table: pa.Table) -> pa.Table:
    """The typed view of an all-string table: same columns and order, typed and nulled."""
    fields: list[Any] = []
    arrays: list[Any] = []
    for name in table.column_names:
        values = [None if v in (None, "") else v for v in table.column(name).to_pylist()]
        kind = TYPED_COLUMNS.get(name, pa.string())
        if kind != pa.string():
            values = [None if v is None else _decimal(name, str(v)) for v in values]
        try:
            arrays.append(pa.array(values, type=kind))
        except (pa.ArrowInvalid, pa.ArrowTypeError) as exc:
            raise TypedViewError(f"{name}: {exc}") from exc
        fields.append(pa.field(name, kind))
    return pa.Table.from_arrays(arrays, schema=pa.schema(fields))


def write_typed_parquet(source: Path, dest: Path) -> dict[str, str]:
    """Write the typed view of `source` to `dest`; return the typed columns' Arrow types."""
    table = typed_table(pq.read_table(source))
    pq.write_table(table, dest)
    return {f.name: str(f.type) for f in table.schema if f.name in TYPED_COLUMNS}


def publish_typed_view(source: Path, dest: Path) -> dict[str, Any]:
    """Publish the typed view of `source` at `dest`, all or nothing; never raise.

    The file is written to a temporary name in `dest`'s directory and renamed into place,
    so a failure leaves no typed file (and no partial one). The result is the manifest's
    `outputs.typed_view` record: `status` "written" with the typed column types, or
    "not_written" with the error. A failure never changes the run's publication.
    """
    tmp = dest.with_name(f".{dest.name}.tmp")
    try:
        types = write_typed_parquet(source, tmp)
        os.replace(tmp, dest)
    except (TypedViewError, OSError, pa.ArrowException) as exc:
        with contextlib.suppress(OSError):
            tmp.unlink()
        return {"status": NOT_WRITTEN, "error": f"{type(exc).__name__}: {exc}"}
    return {
        "status": WRITTEN,
        "typed_columns": types,
        "other_columns": OTHER_COLUMNS,
        "nulls": NULLS,
        "source": "the published string Parquet",
    }
