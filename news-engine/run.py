#!/usr/bin/env python3
"""Bounded shadow research; never writes a public news feed."""
from pathlib import Path
import argparse, subprocess, sys, json
ROOT=Path(__file__).resolve().parent

def call(name,*args):subprocess.run([sys.executable,str(ROOT/name),*map(str,args)],check=True)
p=argparse.ArgumentParser();p.add_argument('--state',type=Path,required=True);p.add_argument('--self-test',action='store_true');a=p.parse_args()
if a.self_test:
 for name in ['collector.py','quality.py','evidence.py']:call(name,'--self-test')
 raise SystemExit(0)
a.state.mkdir(parents=True,exist_ok=True)
# Prioritize a queued evidence search before the collector can consume the shared index budget.
prior=(a.state/'global-verification-queue.json').exists() and (a.state/'global-checkpoint.json').exists()
if prior:call('evidence.py','--live','--directory',a.state,'--collector',ROOT/'collector.py')
call('collector.py','--directory',a.state)
call('quality.py','--checkpoint',a.state/'global-checkpoint.json')
call('evidence.py',*([] if prior else ['--live']),'--directory',a.state,'--collector',ROOT/'collector.py')
r=json.loads((a.state/'global-evidence-review.json').read_text());assert r['published']==r['verified']==0
print('SHADOW RESEARCH COMPLETE — zero auto-published articles')
