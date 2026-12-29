import os
import tempfile

# The tests behave the same whether or not the voice models are installed on this computer.
os.environ["VOICE"] = "off"
# Whichever test file runs first, nothing is written into the project's own data or reports.
_scratch = tempfile.mkdtemp()
os.environ["STATS_DB"] = os.path.join(_scratch, "stats.db")
os.environ["REPORTS_DIR"] = os.path.join(_scratch, "reports")
