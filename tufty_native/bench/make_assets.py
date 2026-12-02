"""Write the standalone suite's test JPEG: python make_assets.py OUT.jpg"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import Image  # noqa: E402

from content import Content  # noqa: E402

frame = Content().frames("pan", 160, 120, 1)[0]
Image.fromarray(frame).save(sys.argv[1], "JPEG", quality=50, optimize=True)
print("wrote", sys.argv[1])
