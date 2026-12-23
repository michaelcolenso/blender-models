"""Original score for the showcase opening + Light (25.5 s), synthesized with numpy only (root env).

  uv run python projects/highland/products/showcase/score.py [out.wav]

Every cue comes from the picture's own timing (opening.py and light.py constants, read from source):
one felt-piano note per ink stroke as it draws on, chords on the 80 BPM grid while the building rises,
a low swell under the cut, and high bell tones while the windows come on. Deterministic (seeded).
"""
import ast
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SR = 48000
FPS = 24
BEAT = 60/80
RNG = np.random.default_rng(80)


def constants(script):
    """Top-level constant assignments of a movement script, without importing it (it needs bpy)."""
    out = {}
    for node in ast.parse((HERE/script).read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                out[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return out


OPEN, LIGHT = constants('opening.py'), constants('light.py')
T_OPEN = OPEN['FRAMES']/FPS
TOTAL = T_OPEN+LIGHT['FRAMES']/FPS


def midi(n):
    return 440*2**((n-69)/12)


def lowpass(x, hi, lo=None):
    spec = np.fft.rfft(x, axis=0)
    f = np.fft.rfftfreq(len(x), 1/SR)
    g = 1/np.sqrt(1+(f/hi)**4)
    if lo:
        g = g/np.sqrt(1+(lo/np.maximum(f, 1e-3))**4)
    return np.fft.irfft(spec*(g[:, None] if x.ndim == 2 else g), len(x), axis=0)


def place(buf, start, sig, pan=.5, gain=1.):
    i = round(start*SR)
    if i >= len(buf) or i < 0:
        return
    sig = sig[:len(buf)-i]
    if sig.ndim == 1:
        buf[i:i+len(sig), 0] += sig*gain*np.sqrt(1-pan); buf[i:i+len(sig), 1] += sig*gain*np.sqrt(pan)
    else:
        buf[i:i+len(sig)] += sig*gain


def felt_piano(freq, dur=4.0, vel=.5):
    t = np.arange(int(dur*SR))/SR
    out = np.zeros_like(t)
    for k in range(1, 10):
        fk = k*freq*np.sqrt(1+.0003*k*k)
        if fk > 12000:
            break
        out += vel**(.6+.15*k)/k**1.2*np.sin(2*np.pi*fk*t+RNG.uniform(0, 6.28))*np.exp(-t*(.8+.4*k))
    return out*np.minimum(t/.008, 1)*.7


def bell(freq, dur=3.0, vel=.4):
    t = np.arange(int(dur*SR))/SR
    out = np.zeros_like(t)
    for ratio, amp, decay in ((1, 1, 1.3), (2.0, .4, 1.9), (2.76, .25, 2.6), (5.4, .1, 4.5)):
        out += amp*np.sin(2*np.pi*freq*ratio*t)*np.exp(-t*decay)
    return out*np.minimum(t/.003, 1)*vel*.25


def pad(notes, dur, level=.05, attack=1.5, release=1.5):
    t = np.arange(int(dur*SR))/SR
    lr = np.zeros((len(t), 2))
    for j, n in enumerate(notes):
        for detune, pan in ((-.06, .25), (0, .5), (.06, .75)):
            f = midi(n+detune)
            v = sum(np.sin(2*np.pi*k*f*t+RNG.uniform(0, 6.28))/k*np.exp(-k/2.8) for k in range(1, 9) if k*f < 8000)
            v = v*(1+.1*np.sin(2*np.pi*(.11+.04*j)*t))
            lr[:, 0] += v*np.sqrt(1-pan); lr[:, 1] += v*np.sqrt(pan)
    env = np.minimum(np.minimum(t/attack, 1), np.clip((dur-t)/release, 0, 1))
    return lr*env[:, None]*level/len(notes)


def reverb(x, seconds=3.2, wet=.35):
    n = int(seconds*SR); t = np.arange(n)/SR
    ir = np.stack([lowpass(RNG.standard_normal(n), 6500, 150)*np.exp(-t*6.9/seconds) for _ in range(2)], 1)
    ir /= np.sqrt((ir**2).sum(0))
    size = len(x)+n
    out = np.stack([np.fft.irfft(np.fft.rfft(x[:, c], size)*np.fft.rfft(ir[:, c], size), size)[:len(x)] for c in range(2)], 1)
    return x*(1-wet)+out*wet


def score():
    buf = np.zeros((int((TOTAL+3)*SR), 2))
    # Ink: one note per stroke, rising pentatonic in D, as the Build modifier reaches it.
    ink0, ink1 = (f/FPS for f in OPEN['INK'])
    strokes = 6
    for i, n in enumerate((62, 66, 69, 71, 74, 76)[:strokes]):
        t = ink0+(ink1-ink0)*i/strokes
        place(buf, t, felt_piano(midi(n), vel=.42), pan=.35+.06*i)
        scratch = lowpass(RNG.standard_normal(int(.5*SR)), 5000, 1800)*np.exp(-np.arange(int(.5*SR))/SR/.18)*.012
        place(buf, t, scratch, pan=.6)
    place(buf, 0, pad([86, 93], ink1+1.5, level=.018, attack=2.0))           # high air over the black frame
    # Rise and Light: chords on the beat grid (whole bars of 4 beats).
    rise0 = OPEN['RISE'][0]/FPS
    bar = 4*BEAT
    prog = [((50, 57, 62, 64, 66), 'Dmaj9'), ((47, 54, 59, 62, 64), 'Bm11'), ((43, 50, 55, 59, 62), 'Gmaj7'),
            ((45, 52, 57, 59, 62), 'Asus'), ((50, 57, 62, 64, 66), 'Dmaj9'), ((42, 49, 54, 57, 61), 'F#m7'),
            ((43, 50, 55, 59, 64), 'Gmaj9')]
    start = round(rise0/BEAT)*BEAT
    t = start; k = 0
    while t+bar <= TOTAL-bar*.5:
        notes = prog[k % len(prog)][0]
        place(buf, t, pad(notes, bar+1.6, level=.05))
        for j, n in enumerate(notes[1:4]):
            place(buf, t+j*BEAT*.5, felt_piano(midi(n+12), vel=.3), pan=.3+.2*j)
        t += bar; k += 1
    final = TOTAL-.05                                               # resolve on D at the last frame
    place(buf, final-bar*.5, pad((38, 50, 57, 62, 66, 69), bar*.5+3.0, level=.06, attack=1.0, release=2.5))
    place(buf, final, felt_piano(midi(74), dur=4.5, vel=.45), pan=.5)
    # Low swell under the rising cut.
    r0, r1 = (f/FPS for f in OPEN['RISE'])
    n = int((r1-r0+1)*SR); tt = np.arange(n)/SR
    swell = lowpass(RNG.standard_normal(n), 400, 40)*np.sin(np.pi*np.minimum(tt/(r1-r0+1), 1))**2*.05
    place(buf, r0, swell)
    # Light: bell tones while the windows come on (sun from +1 deg to -3.5 deg).
    s0, s1 = LIGHT['SUN']
    on0 = T_OPEN+(s0-1)/(s0-s1)*LIGHT['FRAMES']/FPS
    on1 = T_OPEN+(s0+3.5)/(s0-s1)*LIGHT['FRAMES']/FPS
    for i, n in enumerate(RNG.permutation([74, 76, 78, 81, 83, 86, 88, 90, 93, 95])):
        place(buf, on0+(on1-on0)*(i+RNG.uniform(.1, .9))/10, bell(midi(int(n)), vel=.7), pan=RNG.uniform(.2, .8))
    out = reverb(buf)
    out = out[:int((TOTAL+2.5)*SR)]
    fade = np.clip((len(out)/SR-np.arange(len(out))/SR)/2.5, 0, 1)
    out *= fade[:, None]
    return out/np.abs(out).max()*.7


def write(path, x):
    pcm = (np.clip(x, -1, 1)*32767).astype('<i2')
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())


if __name__ == '__main__':
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parents[3]/'build/highland/showcase/score.wav'
    out.parent.mkdir(parents=True, exist_ok=True)
    write(out, score())
    print(f'SCORE {out} {TOTAL:.2f} s picture + 2.5 s tail')
