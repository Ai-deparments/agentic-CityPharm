"""The built-in providers of the rating's axes, in the order the page draws them. A new module = a new file here that
calls `registry.register(Axis(...))`, imported below: the page needs no change."""

from . import davomat, vazifalar, oqish, intizom, oylik, sotuv, tatil  # noqa: F401
