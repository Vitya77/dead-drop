import uuid
from contextvars import ContextVar

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="")


def current_trace_id() -> str:
    """Return the correlation id of the running request or task.

    :returns: The request trace id, or a fresh id when running outside a request.
    """
    return trace_id_var.get() or uuid.uuid4().hex
