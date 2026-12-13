"""One authorized Engineering session per calibration transaction."""

from uuid import uuid4

from engineering.network.client import RemoteError


def apply(client, command, **request):
    transaction = str(uuid4())
    if command == 'calibration-patch':
        evidence = client.call('calibration-revisions', base=request['base'],
                               objects=sorted({edit['object'] for edit in request['edits']}))
        request |= evidence
    target = client.call(command, tx=transaction, **request)
    if isinstance(target, dict):
        if target['conflicts']:
            return {'state': 'REJECTED', 'conflicts': target['conflicts'], 'tx': transaction}
        target = target['target']
    try:
        client.call('prepare', tx=transaction)
    except RemoteError:
        # A known pre-activation rejection can leave a staged transaction.
        try:
            client.call('abort', tx=transaction)
        except (OSError, RemoteError):
            pass
        raise
    try:
        outcome = client.call('activate', tx=transaction)
        observed = client.call('status')
    except RemoteError as error:
        try:
            outcome = client.call('outcome', tx=transaction)
            if outcome == 'PREPARED':
                client.call('abort', tx=transaction)
                return {'state': 'REJECTED', 'detail': str(error), 'tx': transaction}
        except (OSError, RemoteError):
            pass
        return {'state': 'UNCERTAIN', 'target': target, 'tx': transaction, 'detail': str(error)}
    except OSError as error:
        return {'state': 'UNCERTAIN', 'target': target, 'tx': transaction, 'detail': str(error)}
    return {'state': ('CONFIRMED' if outcome == 'APPLIED' and not observed['calibration_fault']
                      and observed['active_revision'] == target else 'UNCERTAIN'),
            'target': target, 'tx': transaction}
