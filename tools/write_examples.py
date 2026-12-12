"""Write the built-in example projects to examples/*.olab (JSON project files)."""
import os

from optlab.model import project_io
from optlab.model.examples import EXAMPLES

OUT = os.path.join(os.path.dirname(__file__), "..", "examples")

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for key, (_title, fn) in EXAMPLES.items():
        p = os.path.join(OUT, f"{key}.olab")
        project_io.save(fn(), p)
        print("wrote", p)
