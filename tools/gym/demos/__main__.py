"""``python -m demos`` runs every demo in turn."""
from . import colreg_safety, grader_release, hull_search

for m in (hull_search, colreg_safety, grader_release):
    print(f"\n===== {m.NAME} =====")
    m.main()
