"""One-shot local conversion tickets; no document text crosses this boundary."""
import logging
import re
import secrets
import threading
import time

DIRECTIONS = frozenset(('en_to_ru', 'ru_to_en'))
FAMILIES = frozenset(('vscode', 'chromium'))
ROUTE_OPS = frozenset(('route_poll', 'route_guard', 'route_finish'))
TICKET_TTL = 2.0
LEASE_TTL = 4.0


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{32}', value) is not None


def valid_route_request(request, *, authenticated=False):
    if not isinstance(request, dict) or type(request.get('version')) is not int or request['version'] != 1:
        return False
    op = request.get('op')
    if not isinstance(op, str) or op not in ROUTE_OPS or not valid_id(request.get('client')):
        return False
    fields = {'version', 'op', 'client'}
    if authenticated:
        fields |= {'token', 'family'}
        if request.get('family') not in ('vscode', 'chromium'):
            return False
        if request['family'] == 'chromium':
            fields.add('browser_pid')
            pid = request.get('browser_pid')
            if type(pid) is not int or not 0 < pid <= 0xffffffff:
                return False
    if op != 'route_poll':
        fields.add('id')
        if not valid_id(request.get('id')):
            return False
    if op == 'route_finish':
        fields.add('result')
        if request.get('result') not in ('verified', 'stopped'):
            return False
    return set(request) == fields


class ConversionRouter:
    def __init__(self, snapshot, enabled, delay_ms, clock=time.monotonic, *, mode="animated"):
        if mode not in ("animated", "instant"):
            raise ValueError("Invalid conversion mode.")
        self.mode = mode
        self.snapshot = snapshot
        self.enabled = dict(enabled)
        self.delay_ms = delay_ms
        self.clock = clock
        self.lock = threading.Lock()
        self.job = None
        self.closed = False
        self.log = logging.getLogger('keyswitcher')

    def _expire(self):
        if self.job and self.clock() >= self.job['deadline']:
            self.log.warning('Adapter route expired (%s). No fallback submitted.', self.job['family'])
            self.job = None

    def _current(self, job):
        if self.closed or job.get('cancelled'):
            return False
        try:
            return self.snapshot(job['family']) == job['target']
        except Exception:
            return False

    def busy(self):
        with self.lock:
            self._expire()
            return self.job is not None

    def publish(self, family, direction, target):
        with self.lock:
            self._expire()
            if (self.closed or self.job or family not in FAMILIES or direction not in DIRECTIONS
                    or not self.enabled.get(direction) or target is None):
                return False
            job = {'id': secrets.token_hex(16), 'family': family, 'direction': direction,
                   'target': target, 'deadline': self.clock() + TICKET_TTL, 'client': None}
            if not self._current(job):
                return False
            self.job = job
            self.log.info('Adapter route queued (%s, %s).', family, direction)
            return True

    def handle(self, request):
        if not valid_route_request(request, authenticated=True):
            return {'version': 1, 'status': 'invalid-request'}
        op, family, client = request['op'], request['family'], request['client']
        with self.lock:
            self._expire()
            job = self.job
            response = lambda status: {'version': 1, 'status': status}
            if self.closed:
                return response('cancelled' if op == 'route_guard' else 'idle')
            # Browser host supplies its own verified ancestor PID, not a JS value.
            # Wrong browsers cannot claim, guard, finish or cancel a ticket.
            if family == 'chromium' and job and job['family'] == family:
                if request['browser_pid'] != job['target'][1]:
                    return response({'route_poll': 'idle', 'route_guard': 'cancelled',
                                     'route_finish': 'ignored'}[op])
            if op == 'route_poll':
                if not job or job['family'] != family or job['client'] is not None:
                    return response('idle')
                if not self._current(job):
                    self.log.info('Adapter route cancelled before claim (%s); focus or input changed.', family)
                    self.job = None
                    return response('idle')
                job['client'] = client
                job['deadline'] = self.clock() + LEASE_TTL
                self.log.info('Adapter route claimed (%s).', family)
                return {**response('command'), 'command': {'id': job['id'], 'direction': job['direction'], 'delay_ms': self.delay_ms, 'mode': self.mode}}
            owns = (job is not None and job['family'] == family and job['client'] == client
                    and job['id'] == request['id'])
            if not owns:
                return response('cancelled' if op == 'route_guard' else 'ignored')
            if op == 'route_finish':
                self.log.info('Adapter route finished (%s, %s).', family, request['result'])
                self.job = None
                return response('finished')
            if not self._current(job):
                if not job.get('cancelled'):
                    self.log.info('Adapter route cancelled (%s); focus or input changed.', family)
                job['cancelled'] = True
                return response('cancelled')
            job['deadline'] = self.clock() + LEASE_TTL
            return response('allowed')

    def close(self):
        with self.lock:
            self.closed = True
            self.job = None
