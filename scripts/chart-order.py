#!/usr/bin/env python3
"""Topological order for Helm's native local chart dependencies."""
from pathlib import Path
from chart_paths import build_index, resolve_dependency
import yaml
ROOT=Path(__file__).resolve().parents[1]
CHARTS=ROOT/'charts'
def metadata():
    paths=build_index(CHARTS)
    charts={name:yaml.safe_load((path/'Chart.yaml').read_text()) for name,path in paths.items()}
    for name,chart in charts.items():
        for dep in chart.get('dependencies',[]):
            if dep['repository'].startswith('file://'):
                resolve_dependency(name,dep['repository'],dep['name'],paths,CHARTS)
    return charts
def order(charts):
    done=[]; visiting=set()
    def visit(n):
        if n in done:return
        if n in visiting:raise ValueError('Cycle at '+n)
        visiting.add(n)
        for dep in charts[n].get('dependencies',[]):
            if dep['repository'].startswith('file://'):
                if dep['name'] not in charts:raise ValueError('Unknown local dependency '+dep['name'])
                visit(dep['name'])
        visiting.remove(n);done.append(n)
    for n in charts:visit(n)
    return done
if __name__=='__main__': print('\n'.join(order(metadata())))
