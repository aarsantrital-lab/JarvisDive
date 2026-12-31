import sys

if sys.argv[1:] == ["doctor"]:
    from .doctor import report
    print(report())
else:
    from .app import run
    sys.exit(run())
