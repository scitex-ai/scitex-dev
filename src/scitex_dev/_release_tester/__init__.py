"""Test the newest SciTeX releases together, once a day.

``_slurm`` is the part for the host: it sends this folder to a compute node, runs
``python -m release_tester`` there and brings the results back. Everything else runs on
the node, where no SciTeX package is installed yet, so it needs only PyYAML
and scitex-logging, which live outside the tested environment.

What is installed and tested: ``seams.yaml``. What the guards of the agents are asked: ``guards.yaml``.
``unreleased/<repository>/`` holds test files that no release contains yet, unchanged but
for the ending .txt; the file of the release is used as soon as there is one.
"""
