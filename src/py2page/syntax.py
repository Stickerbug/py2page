"""Read third-party Python as syntax without emitting its warnings on the builder's stderr."""

import ast
import warnings


def parse(source):
    # Some older CLIs contain strings with backslashes that are warnings on the
    # build host and valid on their target. Keep actual parse errors visible.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        warnings.simplefilter("ignore", DeprecationWarning)
        return ast.parse(source)
