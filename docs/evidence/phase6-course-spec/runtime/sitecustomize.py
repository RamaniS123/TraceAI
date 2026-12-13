"""Local audit only: owned-loopback transport and optional active instrumentation.

Loaded only when this directory is explicitly prepended to PYTHONPATH by the
recorded benchmark command. No application flag or deployed route is added.
"""
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import sys

import httpx


class OwnedLoopbackTransport(httpx.HTTPTransport):
    def handle_request(self, request):
        if request.url.host not in ('127.0.0.1', 'localhost', '::1'):
            raise RuntimeError('The audit transport permits only owned loopback requests')
        return super().handle_request(request)


original_init = httpx.Client.__init__


def local_client(self, *args, **kwargs):
    kwargs.setdefault('transport', OwnedLoopbackTransport())
    original_init(self, *args, **kwargs)


httpx.Client.__init__ = local_client

if os.environ.get('TRACEAI_AUDIT_ACTIVE_MONITORING') == 'true' and 'traceai.main:create_app' in sys.argv:
    from traceai import line_coverage, main

    original_factory = main.create_app

    def measured_factory(*args, **kwargs):
        app = original_factory(*args, **kwargs)
        started = line_coverage.start('audit-benchmark')
        if not started:
            raise RuntimeError('Active-instrumentation benchmark requires monitoring')

        def save_counts():
            Path(os.environ['TRACEAI_AUDIT_COUNTER_REPORT']).write_text(json.dumps({
                'monitoring_started': started, 'code': line_coverage.finish('audit-benchmark'),
                'scope': 'local benchmark; begins after application factory; no reset or test setup'}, indent=2))

        original_lifespan = app.router.lifespan_context

        @asynccontextmanager
        async def measured_lifespan(application):
            async with original_lifespan(application):
                yield
            save_counts()

        app.router.lifespan_context = measured_lifespan
        Path(os.environ['TRACEAI_AUDIT_COUNTER_REPORT']).write_text(json.dumps({
            'monitoring_started': started, 'stage': 'started'}, indent=2))
        return app

    main.create_app = measured_factory
