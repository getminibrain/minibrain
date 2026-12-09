import argparse
from pathlib import Path

import httpx

from minibrain.data.names_download import TIMEOUT, fetch
from minibrain.data.names_models import names_choice, ready


def main() -> None:
    parser = argparse.ArgumentParser(description="Download a names model the way Settings, Data does, for CI")
    parser.add_argument("model", help="en_core_web_sm or en_core_web_lg")
    parser.add_argument("folder", type=Path, help="the folder to put the model's folder in")
    args = parser.parse_args()
    choice = names_choice(args.model)
    if choice is None:
        raise SystemExit(f"no names model called {args.model}")
    out = args.folder.expanduser() / choice.name
    if ready(out):
        print(f"{out} is already there")
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as client:
        recorded = fetch(choice, out, out.with_name(f".{choice.name}.download"), client)
    print(f"{out}: {len(recorded)} files, {choice.size_bytes:,} bytes")


if __name__ == "__main__":
    main()
