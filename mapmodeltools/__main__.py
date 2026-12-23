"""Allow running `python -m mapmodeltools <blend2map|obj2map|map2obj|bsp2obj|info> ...`."""
from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
