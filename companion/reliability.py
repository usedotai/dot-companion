"""Bounded recovery and repeat guards. See THIRD_PARTY_NOTICES.md."""
import json
import time
from email.utils import parsedate_to_datetime


class ModelError(ValueError):
    def __init__(self, code, message, retry_after=None):
        super().__init__(message)
        self.code, self.retry_after = code, retry_after


def model_error(status, payload='', retry_after=None):
    text = str(payload).lower()
    if status in {401, 403}:
        return ModelError('authentication', 'The model service rejected your key. Check your connection in Settings.')
    if status == 402 or any(s in text for s in ('insufficient credit', 'insufficient balance', 'quota exceeded')):
        return ModelError('credits', 'The model service has insufficient credits. Check your account balance.')
    if status == 429:
        delay = 1.0
        if retry_after:
            try: delay = float(retry_after)
            except ValueError:
                try: delay = parsedate_to_datetime(retry_after).timestamp() - time.time()
                except (ValueError, TypeError, OverflowError): pass
        return ModelError('rate_limit', 'The model service is busy. Try again shortly.', max(0, delay))
    if status == 413 or any(s in text for s in ('context_length', 'context length', 'maximum context')):
        return ModelError('context', 'This conversation exceeds the model context. Compact it or choose a larger-context model.')
    if status >= 500:
        return ModelError('service', 'The model service is temporarily unavailable. Your work is saved.')
    return ModelError('request', 'The model rejected this request. Check model compatibility and settings.')


class RepeatGuard:
    def __init__(self):
        self.last = None
        self.count = 0

    def reset(self):
        self.last, self.count = None, 0

    def check(self, name, args):
        if name == 'computer' and args.get('action') in {'observe', 'screenshot', 'status', 'capabilities'}:
            return None
        if name == 'browser' and args.get('action') in {'inspect', 'screenshot', 'status'}:
            return None
        if name == 'computer' and isinstance(args.get('parameters'), dict):
            args = {**args, 'parameters': {key: value for key, value in args['parameters'].items()
                                           if key != 'observation_id'}}
        signature = json.dumps([name, args], sort_keys=True, separators=(',', ':'))
        self.count = self.count + 1 if signature == self.last else 1
        self.last = signature
        if self.count >= 6:
            raise ModelError('tool_loop', 'Stopped a repeated action. Your work is saved; send a new instruction to continue.')
        return 'This action is repeating. Inspect the result and change approach.' if self.count >= 3 else None
