"""Entry point of the windowless core (app/headless.py) that the Decky plugin runs."""
from app.headless import main

if __name__ == "__main__":
    raise SystemExit(main())
