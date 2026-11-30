from .assistant import active


def assistant(request):
    """Expose the active assistant profile to every template as `assistant`."""
    return {'assistant': active()}
