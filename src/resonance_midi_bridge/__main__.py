from __future__ import annotations

import asyncio

from resonance_midi_bridge.app import build_arg_parser, run_from_args


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()
    asyncio.run(run_from_args(args))


if __name__ == "__main__":
    main()