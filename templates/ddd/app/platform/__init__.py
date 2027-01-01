"""Technical resources shared by several contexts (DB/Redis clients, scheduler, shared external clients).

Context-specific adapters (repository implementations, a client only one context uses)
belong in ``app/contexts/{context}/infrastructure/`` instead.
"""
