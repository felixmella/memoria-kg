"""Step 1 extraction package: raw historical text -> structured triples.

Deliberately empty: import from the submodules (`extraction.schema`, `extraction.segment`,
...). Re-exporting them here made importing the schema load the OpenAI client too, which
`run.py --segment-only` is meant to work without.
"""
