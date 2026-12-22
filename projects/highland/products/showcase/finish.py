"""Finish the showcase cut (opening + Light): one picture sequence, score, caption, QC. Root env, ffmpeg.

  uv run python projects/highland/products/showcase/finish.py [--build DIR] [--out FILE]

Reads the rendered frames of opening.py and light.py (run with --step 1) and score.py's WAV, holds the last
frame while the score's tail rings out, fades to black, sets an "Illustrative" strip below the picture on every frame,
normalizes loudness to -16 LUFS / -1.5 dBTP (two-pass, linear gain, so the score's dynamics are kept) and
encodes H.264 + AAC. Then it measures the result: frame count, black frames, frame-to-frame luma jumps
and loudness, written to qc.json beside the film.
"""
import argparse
import json
import re
import subprocess
import sys
from itertools import pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p/'uv.lock').is_file() and (p/'src/bmodels/paths.py').is_file())
FONT = ROOT/'projects/highland/products/installation/immersive-film/assets/fonts/NotoSans-Regular.ttf'
FPS = 24
TAIL = 2.5           # s held after the last rendered frame while the score resolves
CAPTION = 'ILLUSTRATIVE  ·  NOT A CONTRACT DOCUMENT'


def frames(folder):
    manifest = json.loads((folder/'frames.json').read_text())
    if manifest['frames'] != list(range(1, len(manifest['frames'])+1)):
        raise SystemExit(f'{folder} was not rendered with --step 1')
    pngs = sorted(folder.glob('[0-9][0-9][0-9][0-9].png'))
    if len(pngs) != len(manifest['frames']):
        raise SystemExit(f'{folder}: {len(pngs)} frames on disk, {len(manifest["frames"])} expected')
    return pngs, manifest


def run(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--build', type=Path, default=ROOT/'build/highland/showcase')
    p.add_argument('--out', type=Path)
    a = p.parse_args()
    out = a.out or a.build/'Showcase-opening-light.mp4'
    shots = [frames(a.build/'final-opening'), frames(a.build/'final-light')]
    sizes = {tuple(m['size']) for _, m in shots}
    if len(sizes) != 1:
        raise SystemExit(f'shots rendered at different sizes: {sizes}')
    w, h = sizes.pop()
    listing = a.build/'finish-frames.txt'
    listing.write_text(''.join(f"file '{f.resolve()}'\nduration {1/FPS:.6f}\n" for pngs, _ in shots for f in pngs))
    n = sum(len(pngs) for pngs, _ in shots)
    picture = n/FPS
    total = picture+TAIL
    score = a.build/'score.wav'
    # Always regenerate: its cues come from the movement scripts, so a cached WAV can drift from the picture.
    run([sys.executable, str(HERE/'score.py'), str(score)])
    # The disclaimer is a strip below the picture on every frame, never over it (archviz-film-upgrade 8.7),
    # so excerpts and stills keep it. The picture fades out; the strip stays.
    strip = 2*round(h*.03)
    size = max(12, round(strip*.42))
    text = (f"drawtext=fontfile={FONT}:text='{CAPTION}':fontsize={size}:fontcolor=white@0.6:"
            f"x=(w-tw)/2:y={h}+({strip}-th)/2")
    vf = (f"fps={FPS},tpad=stop_mode=clone:stop_duration={TAIL},"
          f"fade=t=out:st={total-1.6:.3f}:d=1.6,pad={w}:{h+strip}:0:0:black,{text},format=yuv420p")
    shape = f"atrim=0:{total:.3f},afade=t=out:st={total-1.6:.3f}:d=1.6"
    target = 'I=-16:TP=-1.5:LRA=11'
    m = json.loads(re.search(r'\{[^{}]*"input_i"[^{}]*\}', run(
        ['ffmpeg', '-i', str(score), '-af', f'{shape},loudnorm={target}:print_format=json', '-f', 'null', '-']
    ).stderr).group(0))
    af = (f"{shape},loudnorm={target}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,"
          "aresample=48000")
    run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', str(listing), '-i', str(score),
         '-vf', vf, '-af', af, '-c:v', 'libx264', '-preset', 'slow', '-crf', '18', '-profile:v', 'high',
         '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', '-t', f'{total:.3f}', str(out)])
    # QC: measured, not assumed.
    probe = json.loads(run(['ffprobe', '-v', 'error', '-count_frames', '-show_entries',
                            'stream=codec_type,nb_read_frames,width,height:format=duration', '-of', 'json', str(out)]).stdout)
    stats = run(['ffmpeg', '-i', str(out), '-vf', f'crop={w}:{h}:0:0,signalstats,metadata=print:file=-',
                 '-f', 'null', '-']).stdout   # the picture only, not the strip
    luma = [float(x) for x in re.findall(r'YAVG=([0-9.]+)', stats)]
    peak = [float(x) for x in re.findall(r'YMAX=([0-9.]+)', stats)]   # a black frame has no bright pixel at all
    first_cut = len(shots[0][0])
    jumps = [abs(b-c) for b, c in pairwise(luma)]
    fade_from = round((total-1.6)*FPS)
    inner = [(i+1, j) for i, j in enumerate(jumps) if 60 < i+1 < fade_from]
    loud = run(['ffmpeg', '-i', str(out), '-af', 'ebur128=peak=true', '-f', 'null', '-']).stderr
    qc = {
        'file': out.name, 'bytes': out.stat().st_size,
        'streams': probe['streams'], 'duration_s': float(probe['format']['duration']),
        'picture_frames': n, 'tail_s': TAIL, 'size': [w, h+strip], 'picture_size': [w, h], 'strip_px': strip,
        'renders': {k: {**m, 'frames': len(m['frames'])} for k, (_, m) in zip(('opening', 'light'), shots)},
        'cut_frame': first_cut+1,
        'luma_jump_at_cut': round(jumps[first_cut-1], 2),
        'max_luma_jump_inside_shots': max(((round(j, 2), i) for i, j in inner if i != first_cut), default=None),
        'black_frames_after_ink': [i+1 for i, y in enumerate(peak) if 60 < i+1 < fade_from and y < 40],
        'integrated_lufs': float(re.findall(r'I:\s+(-?[0-9.]+) LUFS', loud)[-1]),
        'true_peak_dbfs': float(re.findall(r'Peak:\s+(-?[0-9.]+) dBFS', loud)[-1]),
    }
    (out.with_suffix('.qc.json')).write_text(json.dumps(qc, indent=2)+'\n')
    print(json.dumps({k: v for k, v in qc.items() if k not in ('renders', 'streams')}, indent=1))


if __name__ == '__main__':
    main()
