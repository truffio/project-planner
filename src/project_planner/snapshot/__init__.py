"""The viewer snapshot: what the service sends to the read-only viewer.

``types`` holds the contract types, generated from ``contract/snapshot.schema.json``
by ``contract/gen_types.py`` (see ``contract/README.md``). :func:`build_snapshot`
(``build``) turns a plan folder into a schema-valid snapshot.
"""

from project_planner.snapshot.build import build_snapshot

__all__ = ["build_snapshot"]
