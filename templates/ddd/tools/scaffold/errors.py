class ScaffoldError(Exception):
    """A problem the user can fix (bad name, file exists, marker missing). Printed without a traceback, exit 2."""
