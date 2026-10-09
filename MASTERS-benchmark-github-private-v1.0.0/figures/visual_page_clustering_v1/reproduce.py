"""Write regenerated outputs to a separate directory, preserving release artifacts."""
from pathlib import Path
import argparse, os, shutil, subprocess, sys
p=argparse.ArgumentParser()
p.add_argument('--benchmark-root', type=Path)
p.add_argument('--full-analysis', action='store_true')
a=p.parse_args()
src=Path(__file__).resolve().parent
out=src/'reproduced'
if out.exists(): raise SystemExit('reproduced already exists; choose a fresh copy rather than overwrite')
out.mkdir()
for name in ['visual_cluster_statistics.json','visual_features.npz','analyze_visual_features.py','draw_visual_clusters.py','draw_labeled_scatter.py']:
    shutil.copy2(src/name,out/name)
for name in ['thumbnails','feature_masks']: shutil.copytree(src/name,out/name)
env=os.environ.copy()
root=a.benchmark_root.resolve() if a.benchmark_root else src.parents[1]
env['MASTERS_BENCHMARK_ROOT']=str(root)
if a.full_analysis:
    if not (root/'metadata/pages.json').is_file(): raise SystemExit('Full analysis needs the original benchmark repository and metadata/pages.json')
    subprocess.run([sys.executable,str(out/'analyze_visual_features.py')],env=env,check=True)
subprocess.run([sys.executable,str(out/'draw_visual_clusters.py')],env=env,check=True)
subprocess.run([sys.executable,str(out/'draw_labeled_scatter.py')],env=env,check=True)
print('Regenerated figures:',out)
print('Plots may differ in typography across systems. Reproduction is not a new human visual review.')
