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
        if name == 'cloudflared':
            # The standalone cloudflared chart gates its templates on its own
            # enabled value, unlike the bundle selector stripped above.
            values['enabled'] = True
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
        collectors=has(native,'OpenTelemetryCollector')
        assert len(collectors)==2,f'Expected standalone node and cluster collectors, got {len(collectors)}'
        node=next(d for d in collectors if d['metadata']['name']=='shared-telemetry-agent-agent')
        cluster=next(d for d in collectors if d['metadata']['name']=='shared-telemetry-agent-cluster')
        assert node['spec']['mode']=='daemonset' and node['spec']['serviceAccount']=='shared-telemetry-agent-agent'
        assert cluster['spec']['mode']=='deployment' and cluster['spec']['replicas']==1
        assert cluster['spec']['serviceAccount']=='shared-telemetry-agent-cluster'
        assert cluster['spec']['deploymentUpdateStrategy']['type']=='Recreate'
        assert set(cluster['spec']['config']['receivers'])=={'k8s_cluster','k8sobjects'}
        assert 'filelog' not in node['spec']['config']['receivers']
        assert 'kubeletstats' not in node['spec']['config']['receivers']
        assert node['spec']['config']['service']['pipelines']['logs']['receivers']==['otlp']
        assert node['spec']['config']['service']['pipelines']['metrics']['receivers']==['otlp']
        assert node['spec']['config']['service']['pipelines']['traces']['receivers']==['otlp']
        expected_agent_rules=[
            {'apiGroups':[''], 'resources':['pods','namespaces','nodes'], 'verbs':['get','list','watch']},
            {'apiGroups':['apps'], 'resources':['replicasets','deployments','daemonsets','statefulsets'], 'verbs':['get','list','watch']},
            {'apiGroups':['batch'], 'resources':['jobs','cronjobs'], 'verbs':['get','list','watch']},
            {'apiGroups':[''], 'resources':['nodes/stats','nodes/metrics'], 'verbs':['get']},
        ]
        expected_cluster_rules=expected_agent_rules[:3]+[
            {'apiGroups':[''], 'resources':['events','namespaces/status','nodes/spec','pods/status','replicationcontrollers','replicationcontrollers/status','resourcequotas','services','persistentvolumes','persistentvolumeclaims'], 'verbs':['get','list','watch']},
            {'apiGroups':['events.k8s.io'], 'resources':['events'], 'verbs':['get','list','watch']},
            {'apiGroups':['autoscaling'], 'resources':['horizontalpodautoscalers'], 'verbs':['get','list','watch']},
        ]
        roles={d['metadata']['name']:d for d in has(native,'ClusterRole')}
        agent_role=roles['catalog-test-shared-telemetry-agent-agent']
        cluster_role=roles['catalog-test-shared-telemetry-agent-cluster']
        assert agent_role['rules']==expected_agent_rules
        assert cluster_role['rules']==expected_cluster_rules
        bindings={d['metadata']['name']:d for d in has(native,'ClusterRoleBinding')}
        for role in ('agent','cluster'):
            name='catalog-test-shared-telemetry-agent-'+role
            binding=bindings[name]
            assert binding['roleRef']['name']==name
            assert binding['subjects']==[{'kind':'ServiceAccount','name':'shared-telemetry-agent-'+role,'namespace':'catalog-test'}]
        assert has(native,'Cluster')[0]['spec']['storage']['storageClass']=='standard'
        assert next(d for d in has(native,'Certificate') if d['metadata']['name']=='example')['spec']['issuerRef']['name']=='example-issuer'
        assert has(native,'ExternalSecret')[0]['spec']['secretStoreRef']['name']=='example-store'
        # Empty catalog must not create workloads. Library is linted, not rendered.
        for chart in ['postgresql','kafka','rabbitmq','telemetry-agent']:
            assert render(chart,{},minor,'empty-'+chart)==[],f'{chart} creates default resources'
        try:
            render('observability',{'features':{'clickstack':{'enabled':True}}},minor,'clickstack-missing-secrets')
        except RuntimeError as error:
            assert 'ClickStack requires HYPERDX_API_KEY' in str(error),str(error)
        else:
            raise AssertionError('ClickStack must reject enabled rendering without private secret values')
        # Verify strict ciphertext shape and the retained provider-resource templates.
        sealed=render('secrets',{'sealedSecretResources':{'fixture-authentik':{'namespace':'access','encryptedData':{'AUTHENTIK_SECRET_KEY':'QUJDREVGR0hJSktMTU5PUA=='}}}},minor,'strict-sealed-secret')
        assert len(sealed)==1 and sealed[0]['kind']=='SealedSecret' and sealed[0]['metadata']['namespace']=='access'
        assert 'annotations' not in sealed[0]['metadata'] and 'data' not in sealed[0]['spec']['template']
        secret_resources=render('secrets',{
            'secretStores': {'fixture-store': {'namespace': 'access', 'spec': {'provider': {'vault': {'server': 'https://vault.example.invalid'}}}}},
            'clusterSecretStores': {'fixture-cluster-store': {'spec': {'provider': {'vault': {'server': 'https://vault.example.invalid'}}}}},
            'externalSecretResources': {'fixture-external-secret': {'namespace': 'access', 'spec': {
                'secretStoreRef': {'name': 'fixture-store', 'kind': 'SecretStore'},
                'target': {'name': 'fixture-secret'},
            }}},
        },minor,'secret-provider-resources')
        assert {d['kind'] for d in secret_resources}=={'SecretStore','ClusterSecretStore','ExternalSecret'}
        if a.quick:continue
        for cat, root in CHART_PATHS.items():
            for child in read(root/'Chart.yaml').get('dependencies',[]):
                if child['repository'].startswith('file://'):continue
                alias=child.get('alias',child['name'])
                v=copy.deepcopy(overrides.get(cat,{}).get(alias,{}))
                set_path(v,child['condition'],True)
                docs=render(cat,v,minor,'enabled-'+cat+'-'+alias.lower(),crds=True)
                assert docs,f'{cat}/{alias} enabled but rendered nothing'
        for chart in ['postgresql','kafka','rabbitmq','telemetry-agent']:
            path=R/'tests/fixtures'/f'{chart}.yaml'
            if chart=='telemetry-agent':path=R/'examples/telemetry-agent.yaml'
            if path.exists():assert render(chart,read(path),minor,'instance-'+chart)
        database_docs=render('databases',read(R/'tests/fixtures/databases.yaml'),minor,'database-cr-resources')
        expected_database_kinds={
            'PerconaXtraDBCluster','PerconaXtraDBClusterBackup','PerconaXtraDBClusterRestore',
            'ClickHouseInstallation','ClickHouseKeeperInstallation',
            'PerconaServerMongoDB','PerconaServerMongoDBBackup','PerconaServerMongoDBRestore',
        }
        assert {d['kind'] for d in database_docs}==expected_database_kinds
        for doc in database_docs:
            assert doc['apiVersion'] and doc['metadata']['namespace']=='demo'
            annotations=doc['metadata']['annotations']
            assert annotations['helm.sh/resource-policy']=='keep'
            assert annotations['argocd.argoproj.io/sync-options']=='Prune=confirm,Delete=confirm'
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
                    set_path(values,'cloudflared.tunnel.id','11111111-2222-4333-8444-555555555555')
                    set_path(values,'cloudflared.tunnel.existingSecret','tunnel-credentials')
                    set_path(values,'cloudflared.origin.serverName','edge.example.invalid')
                    set_path(values,'cloudflared.hostnames',['app.example.invalid'])
                render_bundle(values,minor,'profile-minimal-'+profile.stem)
    print('Offline renders passed')

if __name__=='__main__':main()
