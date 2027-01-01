# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""M19 emulator package — Olivetti M19 (1986) documented reconstruction.

M5.1a: 8088 CPU core, 1 MB memory, CGA + Plantronics + 640x400 mono video,
minimal PIC/PIT/keyboard organs. Confidence marks in docs/design-spec.md.
"""

from .cpu8088 import CPU, UnimplementedOpcode  # noqa: F401
from .memory import Memory  # noqa: F401
from .video import Video  # noqa: F401
from .organs import PIC8259, PIT8253, Keyboard  # noqa: F401
from .machine import M19  # noqa: F401
