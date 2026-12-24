"""Look every day whether the skill pages of a few packages still say what the code does.

``_run`` is the whole round: ``_releases`` asks PyPI for the newest versions, ``_queue`` chooses
the packages, ``_install`` puts a release into an environment of its own, ``_reader`` lets a
sealed AI read pages against code, ``_report`` and ``_cards`` tell the maintainer.
``_collect.py`` and ``_check_pages.py`` run with the Python of that environment, where
scitex-dev may be missing: they use the standard library only.

Nothing here corrects a page.
"""
