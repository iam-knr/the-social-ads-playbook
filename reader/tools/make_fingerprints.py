import sys
sys.path.insert(0, __file__.rsplit("/tools", 1)[0])
from app import matcher
shots, out = sys.argv[1], sys.argv[2]
print("fingerprinted", matcher.fingerprint_dir(shots, out), "screenshots ->", out)
