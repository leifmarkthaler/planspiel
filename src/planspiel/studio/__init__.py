"""Planspiel Studio - a local, read-only view of Planspiel's results (stage 1).

Decision 0027: Studio is complementary. It reads result folders and calls the
existing public functions; it never computes estimates itself and never writes
into a result folder. The core never imports this package.

    uv pip install "planspiel[studio]"
    python -m planspiel.studio [DIR ...]
"""
