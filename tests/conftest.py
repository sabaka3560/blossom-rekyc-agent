import os, sys, tempfile
_tmp = tempfile.mkdtemp()
os.environ["BS_DB"] = os.path.join(_tmp, "test.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from server import generate  # noqa: E402
generate.build()
