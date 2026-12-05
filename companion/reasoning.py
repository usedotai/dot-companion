"""Reasoning controls require an explicit model-catalog declaration."""
EFFORTS = ('none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra')


def advertised(item):
    value = item.get('supported_reasoning_efforts', item.get('reasoning_efforts', []))
    if not isinstance(value, list): return []
    return [effort for effort in EFFORTS if effort in value]


def parameters(item, effort):
    if effort not in advertised(item):
        raise ValueError('This model has not advertised that reasoning level. Use Default or refresh its model list.')
    supported = item.get('supported_parameters', [])
    if isinstance(supported, list) and 'reasoning' in supported and 'reasoning_effort' not in supported:
        return {'reasoning': {'effort': effort}}
    return {'reasoning_effort': effort}
