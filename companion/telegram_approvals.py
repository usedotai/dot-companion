"""Readable, complete approval details for tools that change local state."""
from datetime import datetime, timezone


def timing(args):
    recurrence = args.get('recurrence')
    if recurrence:
        days = ', '.join(['Mon','Tue','Wed','Thu','Fri','Sat','Sun'][d] for d in recurrence.get('weekdays', []) if type(d) is int and 0 <= d <= 6)
        text = ('Weekly ' + days if recurrence.get('frequency') == 'weekly' else 'Daily') + ' at ' + str(recurrence.get('time', '')) + ' ' + str(recurrence.get('timezone', ''))
    elif args.get('delay_seconds') is not None:
        text = 'In ' + str(args['delay_seconds']) + ' seconds'
    elif args.get('due') is not None:
        try: text = datetime.fromtimestamp(args['due'], timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
        except (ValueError, OverflowError, TypeError): text = 'Invalid time'
    else: text = ''
    if args.get('interval'): text += '\nEvery ' + str(args['interval']) + ' seconds'
    if args.get('clear_recurrence'): text += '\nRemove calendar recurrence'
    if args.get('catch_up') == 'skip': text += '\nSkip if more than ' + str(args.get('grace_seconds', 300)) + ' seconds late'
    elif args.get('catch_up') == 'run_once': text += '\nRun once after missed occurrences'
    return text.strip()


def summary(name, args):
    if name == 'patch_file':
        return 'Edit ' + str(args['path']) + '?\n\nReplace:\n' + str(args['old']) + '\n\nWith:\n' + str(args['new'])
    if name == 'undo_file':
        return 'Restore the previous version of ' + str(args['path']) + '?'
    if name == 'process':
        action = args.get('action')
        if action == 'start': return 'Start this background command?\n' + str(args.get('command', '')) + '\n\nMaximum runtime: ' + str(args.get('lifetime_seconds', 300)) + ' seconds'
        if action == 'write': return 'Send input to process ' + str(args.get('id', '')) + '?\n\n' + str(args.get('text', ''))
        if action == 'stop': return 'Stop process ' + str(args.get('id', '')) + '?'
    if name == 'skill_save':
        return ('Replace ' if args.get('expected_digest') else 'Save ') + str(args.get('name', 'this workflow')) + '?\n' + str(args.get('description', '')) + '\n\n' + str(args.get('content', ''))
    if name in {'schedule', 'update_schedule'}:
        title = 'Schedule this task?' if name == 'schedule' else str(args.get('action', 'Update')).capitalize() + ' schedule ' + str(args.get('id', '')) + '?'
        if name == 'schedule' and args.get('kind') == 'reminder': title = 'Set this reminder?'
        return '\n\n'.join(part for part in (title, str(args.get('task', '')), timing(args)) if part)
    if name == 'browser':
        actions = {'open':'Open this page?', 'new_tab':'Open a browser tab?', 'select_tab':'Switch browser tabs?', 'close_tab':'Close this browser tab?', 'click':'Click this control?', 'fill':'Enter this text?', 'press':'Press this key?', 'scroll':'Scroll this page?', 'hover':'Move over this control?', 'select':'Choose this value?', 'drag':'Drag between these controls?', 'screenshot':'Capture this page?', 'handoff':'Hand browser control to you?', 'inspect':'Read this page?', 'tabs':'List browser tabs?', 'wait':'Wait for the page?'}
        detail = [actions.get(args.get('action'), 'Use the browser?')]
        for field in ('url','name','role','selector','ref','target_ref','text','value','amount','tab_id'):
            if args.get(field) is not None: detail.append(field.replace('_',' ').capitalize() + ': ' + str(args[field]))
        if args.get('allow_local'): detail.append('Allow this local development address')
        return '\n'.join(detail)
    return None
