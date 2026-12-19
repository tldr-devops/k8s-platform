#!/usr/bin/env python3
"""Propagate patch bumps through the local dependency graph.

Chart identity comes from Chart.yaml. Compare package-relative source files with
the selected Git baseline, which must use the current bounded chart layout.
Build tooling only. Run before Helm dependency update; generated locks must be
reviewed.
"""
import argparse
import importlib
from pathlib import Path
import re
import subprocess
import sys

import yaml
from chart_paths import baseline_chart_index, build_index

co=importlib.import_module('chart-order')
R=co.ROOT
C=R/'charts'
# Candidate versions permitted only when the selected Git baseline contains no
# chart tree at all. Keep this map synchronized with the first release candidate
# versions in the versioned chart roots. It is not a registry collision check.
EMPTY_BASELINE_RELEASE_VERSIONS={
    'access':'0.1.3',
    'applications':'0.1.2',
    'autoscaling':'0.1.2',
    'backup':'1.0.2',
    'cloudflared':'2026.0.1',
    'databases':'0.1.2',
    'delivery':'3.0.3',
    'gateway-crds':'1.0.2',
    'gitops-repo':'0.1.1',
    'helpers':'0.1.1',
    'kafka':'4.0.1',
    'networking':'0.2.1',
    'object-storage':'0.1.1',
    'observability':'0.1.2',
    'platform-apps':'0.1.5',
    'postgresql':'18.0.1',
    'rabbitmq':'0.1.1',
    'rabbitmq-operator':'2.0.1',
    'secrets':'0.1.3',
    'security':'0.3.0',
    'storage':'1.0.2',
    'telemetry-agent':'0.1.4',
    'telemetry-agent-standalone':'0.1.1',
    'tenants':'0.2.0',
}
NEW_CHART_INITIAL_RELEASE_VERSIONS={
    'telemetry-agent-standalone':'0.1.0',
}


def git(*args,check=True):
    return subprocess.run(['git',*args],cwd=R,text=True,capture_output=True,check=check).stdout


def git_bytes(*args):
    return subprocess.run(['git',*args],cwd=R,capture_output=True,check=True).stdout


def version(v):
    if not isinstance(v,str) or not re.fullmatch(r'\d+\.\d+\.\d+',v):
        raise ValueError('Only stable SemVer chart releases supported: '+str(v))
    return tuple(map(int,v.split('.')))


def bump(v):
    a,b,c=version(v)
    return f'{a}.{b}.{c+1}'


def tree_entries(base):
    output=git_bytes('ls-tree','-r','-z',base,'--','charts/')
    entries=[]
    for record in output.split(b'\0'):
        if not record:
            continue
        header,path=record.split(b'\t',1)
        mode=header.split(b' ',1)[0].decode('ascii')
        entries.append((mode,path.decode('utf-8','surrogateescape')))
    return entries


def current_sources(chart_root):
    result={}
    for path in chart_root.rglob('*'):
        relative=path.relative_to(chart_root)
        if relative.parts and relative.parts[0]=='charts':
            continue
        if path.is_file() and not path.is_symlink():
            result[relative.as_posix()]=path.read_bytes()
    return result


def baseline_sources(chart_root,entries,base):
    prefix=chart_root.rstrip('/')+'/'
    result={}
    for _,path in entries:
        if not path.startswith(prefix):
            continue
        relative=path[len(prefix):]
        if not relative or relative.split('/',1)[0]=='charts':
            continue
        result[relative]=git_bytes('show',f'{base}:{path}')
    return result


def package_sources_changed(current_root,baseline_root,entries,base):
    return current_sources(current_root)!=baseline_sources(baseline_root,entries,base)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--base',default='origin/main',help='Git baseline with chart versions in the current bounded chart layout')
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    base=git('rev-parse','--verify',f'{args.base}^{{commit}}',check=False).strip()
    if not base:
        sys.exit(f'Missing baseline Git commit: {args.base}')

    paths=build_index(C)
    charts=co.metadata()
    entries=tree_entries(base)
    documents={}

    def read_baseline_chart(path):
        if path not in documents:
            raw=git('show',f'{base}:{path}',check=False)
            if not raw:
                raise ValueError(f'Missing baseline Chart.yaml: {path}')
            document=yaml.safe_load(raw)
            if not isinstance(document,dict):
                raise ValueError(f'Invalid baseline Chart.yaml: {path}')
            documents[path]=document
        return documents[path]

    baseline_roots=baseline_chart_index(entries,read_baseline_chart)
    baseline_versions={}
    for name,chart_root in baseline_roots.items():
        baseline_path=chart_root+'/Chart.yaml'
        document=read_baseline_chart(baseline_path)
        if not isinstance(document.get('version'),str):
            raise ValueError(f'Missing baseline chart version: {baseline_path}')
        baseline_versions[name]=document['version']
        version(baseline_versions[name])

    if not baseline_roots:
        if entries:
            sys.exit('Baseline has charts/ content but no current chart roots; refusing the empty-baseline release gate')
        if set(paths)!=set(EMPTY_BASELINE_RELEASE_VERSIONS):
            missing=sorted(set(paths)-set(EMPTY_BASELINE_RELEASE_VERSIONS))
            stale=sorted(set(EMPTY_BASELINE_RELEASE_VERSIONS)-set(paths))
            details=[]
            if missing:
                details.append('missing initial version policy for: '+', '.join(missing))
            if stale:
                details.append('initial version policy has unknown charts: '+', '.join(stale))
            sys.exit('Empty-baseline chart identity mismatch; '+'; '.join(details))
        for name in sorted(paths):
            if name == 'platform-apps':
                continue  # Validated independently by platform-release.py.
            current=yaml.safe_load((paths[name]/'Chart.yaml').read_text())
            expected=EMPTY_BASELINE_RELEASE_VERSIONS[name]
            if current.get('version')!=expected:
                sys.exit(
                    f'First-release version mismatch for {name}: expected {expected}, '
                    f'found {current.get("version")}'
                )
    else:
        missing=sorted(set(paths)-set(baseline_roots)-{'platform-apps'})
        unknown=sorted(set(missing)-set(NEW_CHART_INITIAL_RELEASE_VERSIONS))
        if unknown:
            sys.exit('Missing current chart identities from selected baseline: '+', '.join(unknown))
        for name in missing:
            current=yaml.safe_load((paths[name]/'Chart.yaml').read_text())
            expected=NEW_CHART_INITIAL_RELEASE_VERSIONS[name]
            if current.get('version')!=expected:
                sys.exit(
                    f'Initial version mismatch for new chart {name}: expected {expected}, '
                    f'found {current.get("version")}'
                )

    changed=set()
    for name,current_root in paths.items():
        if name not in baseline_roots:
            continue
        baseline_root=baseline_roots[name]
        if package_sources_changed(current_root,baseline_root,entries,base):
            changed.add(name)

    modified=[]
    for n in co.order(charts):
        if n == 'platform-apps':
            continue
        c=charts[n]
        before=yaml.safe_dump(c,sort_keys=False)
        for dep in c.get('dependencies',[]):
            if dep['repository'].startswith('file://'):
                target=charts[dep['name']]['version']
                if dep['version']!=target:
                    dep['version']=target
                    changed.add(n)
        if n in baseline_versions:
            if version(c['version'])<version(baseline_versions[n]):
                sys.exit(f'{n} version regressed')
            if n in changed and c['version']==baseline_versions[n]:
                c['version']=bump(baseline_versions[n])
        after=yaml.safe_dump(c,sort_keys=False)
        if before!=after:
            modified.append(n)
            if not args.check:
                (paths[n]/'Chart.yaml').write_text(after)

    if args.check and modified:
        sys.exit('Unpropagated versions: '+', '.join(modified)+'; run scripts/version-charts.py --base '+args.base)
    print('Chart version graph consistent' if not modified else 'Updated: '+', '.join(modified))


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,yaml.YAMLError) as exc:
        sys.exit(str(exc))
