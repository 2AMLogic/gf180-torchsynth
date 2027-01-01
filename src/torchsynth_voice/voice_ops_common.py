"""Stdlib-only helpers shared by the signal and timing voice-ops adapters (#633).

The one definition of what ``signal_voice_ops`` and ``timing_voice_ops`` each
used to carry a copy of: the realisation refusal, the manifest digest
(``canonical``, ``frozen_inventory_digest``) and the binary32 slot codec
(``floats``, ``pack``, ``to_binary32``, ``numerically_equal``). Both adapters
re-export every name; reach them through an adapter (``ops.floats``).

Constraints: a leaf. Python 3.9 compatible, stdlib imports only and nothing
from the package, because an adapter the worker loaded by path loads this file
by path too. That adapter executes its own copy, so its ``RealisationRefused``
is not this module's class object.
"""

import array
import hashlib
import json
import math
import struct
import sys


class RealisationRefused(ValueError):
    """A declared realisation precondition does not hold; nothing is written."""


def require(condition, reason):
    if not condition:
        raise RealisationRefused(reason)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")


def frozen_inventory_digest(manifest):
    """The manifest's frozen digest, recomputed exactly as its validator does."""
    body = {
        "inventory": manifest["inventory"],
        "sensitivity_inventory": manifest["sensitivity_inventory"],
        "supporting": manifest["supporting"],
        "cases": manifest["cases"],
        "detectors": manifest["detectors"],
    }
    return sha256(canonical(body))


def _require_little_endian():
    require(sys.byteorder == "little", "realisations require little-endian binary32")


def floats(data, frame=None):
    """Decode little-endian binary32 slot bytes; optional exact frame check."""
    _require_little_endian()
    require(type(data) is bytes and len(data) % 4 == 0, "slot bytes are not binary32")
    if frame is not None:
        require(
            len(data) == 4 * frame,
            "slot frame mismatch: declared "
            + str(frame)
            + " samples, observed "
            + str(len(data) // 4),
        )
    values = array.array("f")
    values.frombytes(data)
    require(all(math.isfinite(x) for x in values), "nonfinite slot value")
    return values


def pack(values):
    """Round binary64 values to binary32 (nearest) and return the slot bytes."""
    _require_little_endian()
    out = array.array("f", values)
    require(all(math.isfinite(x) for x in out), "nonfinite replacement value")
    return out.tobytes()


def to_binary32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def numerically_equal(left, right):
    """Value equality of two binary32 slots (0.0 == -0.0), frame included."""
    a, b = floats(left), floats(right)
    return len(a) == len(b) and all(x == y for x, y in zip(a, b))
