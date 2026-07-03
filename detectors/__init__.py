"""Detection signals for Provenance Guard.

Each detector takes text (or metadata) and returns a dict with, at minimum, a
`score` in [0, 1] = the probability THIS signal assigns to "AI-generated".
"""
