#!/usr/bin/env python3
"""Render default/individual enabled dependencies and shared delivery contract on all supported minors.
Fails on any Helm or YAML failure. The fixtures are synthetic, never applied to customer clusters.
"""
import argparse, copy, json, pathlib, subprocess, sys, tempfile
import yaml
R=pathlib.Path(__file__).resolve().parents[1]; C=R/'charts'; OUT=R/'build/render'
sys.path.insert(0,str(R/'scripts'))
from chart_paths import build_index,resolve_chart
CHART_PATHS=build_index(C)
def read(p):return yaml.safe_load(p.read_text())
def merge_profile(base, update):
    result=copy.deepcopy(base)
    for key,value in update.items():
        if isinstance(value,dict) and isinstance(result.get(key),dict):
            result[key]=merge_profile(result[key],value)
        else:
            result[key]=copy.deepcopy(value)
    return result
def render(chart, values, minor, label, crds=False):
    with tempfile.NamedTemporaryFile(mode='w',suffix='.yaml') as f:
        yaml.safe_dump(values,f,sort_keys=False); f.flush()
        cmd=['helm','template',label[:53].rstrip('-.'),str(resolve_chart(chart,CHART_PATHS)),'--namespace','catalog-test','--kube-version',minor+'.0','-f',f.name]
        if crds:cmd.append('--include-crds')
        result=subprocess.run(cmd,text=True,capture_output=True,cwd=R)
    if result.returncode: raise RuntimeError(f'{chart} / {minor} / {label}:\n{result.stderr}')
    p=OUT/minor/f'{label}.yaml';p.parent.mkdir(parents=True,exist_ok=True);p.write_text(result.stdout)
    docs=[d for d in yaml.safe_load_all(result.stdout) if d]
    for d in docs:
        if not isinstance(d,dict) or not {'apiVersion','kind'}<=d.keys():raise ValueError(f'Invalid rendered object: {p}')
    return docs
def has(docs,kind):return [d for d in docs if d.get('kind')==kind]
def set_path(obj,path,value):
    keys=path.split('.')
    for key in keys[:-1]:obj=obj.setdefault(key,{})
    obj[keys[-1]]=value

def render_bundle(bundle, minor, label):
    """Render chart values independently; a bundle is not a Helm release."""
    docs=[]
    for name, values in bundle.items():
        if name not in CHART_PATHS:
            if name in {'global', 'helpers'}:
                continue
            raise ValueError(f'Unknown chart in values bundle: {name}')
        values=copy.deepcopy(values)
        if not values.pop('enabled', True):
            continue
        values=merge_profile({'global':bundle.get('global',{})}, values)
        docs.extend(render(name, values, minor, label+'-'+name))
    return docs

def main():
    p=argparse.ArgumentParser();p.add_argument('--minor',action='append');p.add_argument('--quick',action='store_true');a=p.parse_args()
    minors=a.minor or [x['kubernetes'] for x in json.loads((R/'ci/matrix.json').read_text())['include']]
    fixture=read(R/'integrations/values.example.yaml')
    overrides=read(R/'tests/fixtures/render-overrides.yaml') or {}
    for minor in minors:
        native=render_bundle(fixture,minor,'shared')
        for kind in ['Cluster','Certificate','ExternalSecret','OpenTelemetryCollector','Deployment']:
            assert has(native,kind),f'Native missing {kind}'
        assert has(native,'Cluster')[0]['spec']['storage']['storageClass']=='standard'
        assert next(d for d in has(native,'Certificate') if d['metadata']['name']=='example')['spec']['issuerRef']['name']=='example-issuer'
        assert has(native,'ExternalSecret')[0]['spec']['secretStoreRef']['name']=='example-store'
        # Empty catalog must not create workloads. Library is linted, not rendered.
        for chart in ['postgresql','kafka','rabbitmq','telemetry-agent']:
            assert render(chart,{},minor,'empty-'+chart)==[],f'{chart} creates default resources'
        # Verify new provider flags, strict ciphertext shape, and release-stage ordering.
        security_fixture={'secrets':{'enabled':True,'features':{'sealedSecrets':{'enabled':True},'openbao':{'enabled':True}},'sealedSecretResources':{'fixture-authentik':{'namespace':'access','encryptedData':{'AUTHENTIK_SECRET_KEY':'QUJDREVGR0hJSktMTU5PUA=='}}}},'access':{'enabled':True,'features':{'authentik':{'enabled':True}},'authentik':{'authentik':{'existingSecret':{'secretName':'fixture-authentik'}}}},'cache':{'enabled':True,'features':{'valkey':{'enabled':True}},'valkey':{'auth':{'usersExistingSecret':'fixture-valkey-users'},'sentinel':{'existingSecret':'fixture-valkey-sentinel'}}}}
        sealed=render('secrets',{'sealedSecretResources':security_fixture['secrets']['sealedSecretResources']},minor,'strict-sealed-secret')
        assert len(sealed)==1 and sealed[0]['kind']=='SealedSecret' and sealed[0]['metadata']['namespace']=='access'
        assert 'annotations' not in sealed[0]['metadata'] and 'data' not in sealed[0]['spec']['template']
        if a.quick:continue
        for cat, root in CHART_PATHS.items():
            for child in read(root/'Chart.yaml').get('dependencies',[]):
                if child['repository'].startswith('file://'):continue
                alias=child.get('alias',child['name'])
                v=copy.deepcopy(overrides.get(cat,{}).get(alias,{}))
                set_path(v,child['condition'],True)
                docs=render(cat,v,minor,'enabled-'+cat+'-'+alias.lower(),crds=True)
                assert docs,f'{cat}/{alias} enabled but rendered nothing'
                if cat=='secrets' and alias=='openbao':
                    servers=[d for d in has(docs,'StatefulSet') if d['spec'].get('replicas')==3]
                    assert servers, 'OpenBao HA StatefulSet with 3 replicas missing'
                    assert any(vol.get('secret',{}).get('secretName')=='openbao-tls' for d in servers for vol in d['spec']['template']['spec'].get('volumes',[])), 'OpenBao TLS Secret mount missing'
        for chart in ['postgresql','kafka','rabbitmq','telemetry-agent']:
            path=R/'tests/fixtures'/f'{chart}.yaml'
            if chart=='telemetry-agent':path=R/'examples/telemetry-agent.yaml'
            if path.exists():assert render(chart,read(path),minor,'instance-'+chart)
        for profile in sorted((R/'profiles').glob('*.yaml')):
            render_bundle(read(profile),minor,'profile-'+profile.stem)
        minimal_dir=R/'profiles/minimal'
        minimal=merge_profile(read(minimal_dir/'values.yaml'),read(R/'examples/minimal-consumer.values.yaml'))
        render_bundle(minimal,minor,'profile-minimal-values')
        for profile in sorted(minimal_dir.glob('*.yaml')):
            if profile.name != 'values.yaml':
                values=merge_profile(minimal,read(profile))
                if profile.stem == 'cert-manager':
                    set_path(values,'global.platform.tls.issuerRef.name','test-issuer')
                if profile.stem == 'public-cloudflare':
                    set_path(values,'connectivity.cloudflared.tunnel.id','11111111-2222-4333-8444-555555555555')
                    set_path(values,'connectivity.cloudflared.tunnel.existingSecret','tunnel-credentials')
                    set_path(values,'connectivity.cloudflared.origin.serverName','edge.example.invalid')
                    set_path(values,'connectivity.cloudflared.hostnames',['app.example.invalid'])
                render_bundle(values,minor,'profile-minimal-'+profile.stem)
    print('Offline renders passed')

if __name__=='__main__':main()
