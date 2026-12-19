"""Name -> method module. The engine advertises exactly these names in its handshake."""

from . import (
    core_age_model,
    core_ages,
    core_bacon,
    core_columns,
    core_depths,
    multiproxy_core_test,
    multiproxy_labels,
    multiproxy_predict,
    multiproxy_samples,
    multiproxy_train,
    section_intervals,
)
from .errors import MethodError

METHODS = {section_intervals.NAME: section_intervals, core_ages.NAME: core_ages, core_depths.NAME: core_depths,
           core_age_model.NAME: core_age_model, core_bacon.NAME: core_bacon, core_columns.NAME: core_columns,
           multiproxy_samples.NAME: multiproxy_samples, multiproxy_labels.NAME: multiproxy_labels,
           multiproxy_train.NAME: multiproxy_train, multiproxy_core_test.NAME: multiproxy_core_test,
           multiproxy_predict.NAME: multiproxy_predict}


def get(name: str):
    """The method module for ``name`` (for example ``"section.intervals/1"``); unknown names are unsupported."""
    try:
        return METHODS[name]
    except (KeyError, TypeError):
        raise MethodError("UNSUPPORTED_METHOD", "method") from None
