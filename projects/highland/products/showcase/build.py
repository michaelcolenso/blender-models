"""Check the showcase shot list (bpy-free, runs in the root environment and in CI).

  python projects/highland/products/showcase/build.py --check
"""
import ast
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BEAT = 60/80  # seconds per beat at 80 BPM
FORBIDDEN = ('highland', '200 w', 'a2.', 'a3.', 'p2.', 'p3.', 'seattle')  # generalized: nothing identifying on screen


# Movement scripts and the shot-list entries they render; their frame counts must agree (the score and
# the cut between shots are timed from these constants).
SCRIPTS = {'opening.py': ('1-ink', '2-assembly'), 'light.py': ('3-light',)}


def constants(script):
    out = {}
    for node in ast.parse((HERE/script).read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                out[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return out


def check():
    spec = json.loads((HERE/'shots.json').read_text())
    errors = []
    total = 0.
    for m in spec['movements']:
        for key in ('id', 'seconds', 'title', 'picture', 'features'):
            if key not in m:
                errors.append(f"{m.get('id')}: missing {key}")
        beats = m['seconds']/BEAT
        if abs(beats-round(beats)) > 1e-6:
            errors.append(f"{m['id']}: {m['seconds']} s is not a whole number of beats")
        on_screen = (m['title']+' '+m['picture']).lower()
        errors += [f"{m['id']}: identifying text '{w}' on screen" for w in FORBIDDEN if w in on_screen]
        total += m['seconds']
    seconds = {m['id']: m['seconds'] for m in spec['movements']}
    for script, ids in SCRIPTS.items():
        c = constants(script)
        want = sum(seconds[i] for i in ids)
        if abs(c['FRAMES']/c['FPS']-want) > 1e-6:
            errors.append(f"{script}: {c['FRAMES']} frames at {c['FPS']} fps != {want} s in shots.json for {', '.join(ids)}")
    if not 45 <= total <= 75:
        errors.append(f'runtime {total} s outside 45-75 s')
    for e in errors:
        print('FAIL', e)
    print(f"{len(spec['movements'])} movements, {total:.1f} s" + ('' if errors else ', ok'))
    return not errors


if __name__ == '__main__':
    sys.exit(0 if check() else 1)
