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
def merge_values(base, update):
    result=copy.deepcopy(base)
    for key,value in update.items():
        if isinstance(value,dict) and isinstance(result.get(key),dict):
                result[key]=merge_values(result[key],value)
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
        values=merge_values({'global':bundle.get('global',{})}, values)
        docs.extend(render(name, values, minor, label+'-'+name))
    return docs

def main():
    p=argparse.ArgumentParser();p.add_argument('--minor',action='append');p.add_argument('--quick',action='store_true');a=p.parse_args()
    minors=a.minor or [x['kubernetes'] for x in json.loads((R/'ci/matrix.json').read_text())['include']]
    fixture=read(R/'tests/fixtures/render-bundle.yaml')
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
        assert cluster['spec']['ports']==[
            {'name':'otlp-grpc','port':4317},
            {'name':'otlp-http','port':4318},
        ]
        assert set(cluster['spec']['config']['receivers'])=={'otlp','prometheus','k8s_cluster','k8sobjects'}
        assert 'filelog' not in node['spec']['config']['receivers']
        assert 'kubeletstats' not in node['spec']['config']['receivers']
        assert 'hostmetrics' in node['spec']['config']['receivers']
        assert node['spec']['config']['service']['pipelines']['logs']['receivers']==['otlp']
        assert node['spec']['config']['service']['pipelines']['metrics']['receivers']==['otlp','hostmetrics']
        assert node['spec']['config']['service']['pipelines']['traces']['receivers']==['otlp']
        assert node['spec']['config']['service']['pipelines']['logs']['exporters']==['otlp/gateway']
        assert cluster['spec']['config']['service']['pipelines']['traces']['exporters']==['otlp/clickstack','spanmetrics']
        assert cluster['spec']['config']['service']['pipelines']['logs/count']['exporters']==['count']
        assert 'transform/log_count' in cluster['spec']['config']['service']['pipelines']['logs/count']['processors']
        assert cluster['spec']['config']['service']['pipelines']['metrics/log-count']['processors']==['memory_limiter','resource/log_count_platform','batch']
        scrape_config=cluster['spec']['config']['receivers']['prometheus']['config']['scrape_configs']
        assert {scrape['kubernetes_sd_configs'][0]['role'] for scrape in scrape_config}=={'pod','service'}
        for scrape in scrape_config:
            opt_in=next(rule for rule in scrape['relabel_configs'] if rule['action']=='keep')
            assert 'prometheus_io_scrape' in opt_in['source_labels'][0]
            assert 'prometheus_io_scrape' in opt_in['source_labels'][1]
        expected_agent_rules=[
            {'apiGroups':[''], 'resources':['pods','namespaces'], 'verbs':['get','list','watch']},
            {'apiGroups':['apps'], 'resources':['replicasets','deployments','daemonsets','statefulsets'], 'verbs':['get','list','watch']},
            {'apiGroups':['batch'], 'resources':['jobs','cronjobs'], 'verbs':['get','list','watch']},
        ]
        expected_cluster_rules=[
            {'apiGroups':[''], 'resources':['pods','namespaces','nodes','services','events','namespaces/status','nodes/spec','pods/status','replicationcontrollers','replicationcontrollers/status','resourcequotas','persistentvolumes','persistentvolumeclaims'], 'verbs':['get','list','watch']},
            {'apiGroups':['apps'], 'resources':['replicasets','deployments','daemonsets','statefulsets'], 'verbs':['get','list','watch']},
            {'apiGroups':['batch'], 'resources':['jobs','cronjobs'], 'verbs':['get','list','watch']},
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
        operator_example=render(
            'telemetry-agent',
            read(resolve_chart('telemetry-agent',CHART_PATHS)/'examples/collector.yaml'),
            minor,
            'operator-telemetry-example',
        )
        example_agent=next(d for d in has(operator_example,'OpenTelemetryCollector') if d['metadata']['name']=='operator-telemetry-example-agent')
        example_agent_config=example_agent['spec']['config']
        assert {'filelog','hostmetrics','kubeletstats'}<=set(example_agent_config['receivers'])
        assert example_agent_config['service']['pipelines']['logs']['receivers']==['otlp','filelog']
        assert example_agent_config['service']['pipelines']['metrics']['receivers']==['otlp','kubeletstats','hostmetrics']
        assert example_agent_config['service']['pipelines']['traces']['exporters']==['otlp/gateway']
        example_custom_attr=next(attr for attr in example_agent_config['processors']['resource/platform']['attributes'] if attr['key']=='platform.team')
        assert example_custom_attr=={'key':'platform.team','value':'example','action':'upsert'}
        for backend in ('victoria','grafana'):
            backend_values=copy.deepcopy(read(resolve_chart('telemetry-agent',CHART_PATHS)/'examples/collector.yaml'))
            backend_values['exporter'].update({
                'backend':backend,
                'endpoint':f'https://{backend}.example.invalid',
                'signalEndpoints':{
                    'traces':f'https://{backend}.example.invalid/v1/traces',
                    'metrics':f'https://{backend}.example.invalid/v1/metrics',
                    'logs':f'https://{backend}.example.invalid/v1/logs',
                },
                'authSecretRef':{'name':f'{backend}-auth','key':'authorization'},
            })
            backend_docs=render('telemetry-agent',backend_values,minor,'operator-telemetry-'+backend)
            backend_cluster=next(d for d in has(backend_docs,'OpenTelemetryCollector') if d['metadata']['name']==f'operator-telemetry-{backend}-cluster')
            backend_config=backend_cluster['spec']['config']
            backend_exporter=f'otlphttp/{backend}'
            assert backend_config['service']['pipelines']['traces']['exporters']==[backend_exporter,'spanmetrics']
            assert backend_config['service']['pipelines']['metrics']['exporters']==[backend_exporter]
            assert backend_config['service']['pipelines']['logs']['exporters']==[backend_exporter]
            assert backend_config['exporters'][backend_exporter]['traces_endpoint']==f'https://{backend}.example.invalid/v1/traces'
            auth=next(env for env in backend_cluster['spec']['env'] if env['name']=='TELEMETRY_EXPORTER_AUTHORIZATION')
            assert auth['valueFrom']['secretKeyRef']=={'name':f'{backend}-auth','key':'authorization'}
        # Empty catalog must not create workloads. Library is linted, not rendered.
        for chart in ['postgresql','kafka','rabbitmq','telemetry-agent','telemetry-agent-standalone']:
            assert render(chart,{},minor,'empty-'+chart)==[],f'{chart} creates default resources'
        standalone_root=resolve_chart('telemetry-agent-standalone',CHART_PATHS)
        clickstack_values=read(standalone_root/'examples/clickstack-values.yaml')
        standalone=render('telemetry-agent-standalone',clickstack_values,minor,'standalone-telemetry-clickstack')
        node_ds=next(d for d in has(standalone,'DaemonSet') if d['metadata']['name']=='standalone-telemetry-clickstack-telemetry-node-agent-agent')
        gateway_deploy=next(d for d in has(standalone,'Deployment') if d['metadata']['name']=='standalone-telemetry-clickstack-telemetry-gateway')
        gateway_svc=next(d for d in has(standalone,'Service') if d['metadata']['name']=='standalone-telemetry-clickstack-telemetry-gateway')
        assert gateway_deploy['spec']['replicas']==1
        assert gateway_svc['spec']['type']=='ClusterIP'
        assert {(port['name'],port['port']) for port in gateway_svc['spec']['ports']}=={('otlp',4317),('otlp-http',4318)}
        node_pod=node_ds['spec']['template']['spec']
        node_container=node_pod['containers'][0]
        assert node_container['image'].endswith('@sha256:3e18fe04181de50bdd72e23ad4a4d6214b54351e63d496f1c58127cc4541ad7f')
        assert node_pod['nodeSelector']=={'kubernetes.io/os':'linux'}
        assert node_pod['tolerations']==[{'operator':'Exists'}]
        assert node_pod.get('hostNetwork',False) is False and node_pod.get('hostPID',False) is False
        assert node_container['securityContext']['privileged'] is False
        assert node_container['securityContext']['readOnlyRootFilesystem'] is True
        assert not node_container['securityContext'].get('capabilities',{}).get('add')
        host_paths={volume['name']:volume['hostPath']['path'] for volume in node_pod['volumes'] if 'hostPath' in volume}
        assert host_paths['varlogpods']=='/var/log/pods'
        assert host_paths['host-proc']=='/proc' and host_paths['host-sys']=='/sys'
        assert host_paths['varlibotelcol']=='/var/lib/otelcol'
        mounts={mount['name']:mount for mount in node_container['volumeMounts']}
        assert mounts['varlogpods']['readOnly'] is True
        assert mounts['varlibdockercontainers']['readOnly'] is True
        assert mounts['host-proc']['readOnly'] is True and mounts['host-sys']['readOnly'] is True
        assert mounts['varlibotelcol'].get('readOnly',False) is False
        gateway_pod=gateway_deploy['spec']['template']['spec']
        gateway_container=gateway_pod['containers'][0]
        assert gateway_container['image'].endswith('@sha256:3e18fe04181de50bdd72e23ad4a4d6214b54351e63d496f1c58127cc4541ad7f')
        assert gateway_pod.get('hostNetwork',False) is False and gateway_pod.get('hostPID',False) is False
        assert gateway_container['securityContext']['runAsNonRoot'] is True
        assert gateway_container['securityContext']['privileged'] is False
        configs=[yaml.safe_load(configmap['data']['relay']) for configmap in has(standalone,'ConfigMap') if 'relay' in configmap.get('data',{})]
        node_config=next(config for config in configs if 'file_log' in config.get('receivers',{}))
        gateway_config=next(config for config in configs if 'prometheus' in config.get('receivers',{}))
        assert {'host_metrics','kubelet_stats','file_log'}<=set(node_config['receivers'])
        assert node_config['exporters']['otlp_grpc']['endpoint']=='standalone-telemetry-clickstack-telemetry-gateway:4317'
        assert gateway_config['receivers']['otlp']['protocols'].keys()=={'grpc','http'}
        assert gateway_config['service']['pipelines']['traces']['exporters']==['otlp_grpc','spanmetrics']
        assert gateway_config['service']['pipelines']['metrics']['receivers']==['otlp','prometheus','spanmetrics']
        assert gateway_config['service']['pipelines']['logs']['exporters']==['otlp_grpc']
        assert gateway_config['service']['pipelines']['logs/count']['exporters']==['count']
        assert 'resource/custom' not in gateway_config['service']['pipelines']['metrics/log-count']['processors']
        assert gateway_config['service']['pipelines']['metrics/log-count']['processors']==['memory_limiter','resource/platform','batch']
        assert gateway_config['processors']['resource/platform']['attributes']==[
            {'key':'k8s.cluster.name','value':'example-cluster','action':'upsert'},
            {'key':'deployment.environment.name','value':'development','action':'upsert'},
        ]
        assert gateway_config['processors']['resource/custom']['attributes']==[
            {'key':'platform.team','value':'example','action':'upsert'},
        ]
        assert gateway_config['connectors']['spanmetrics']['aggregation_cardinality_limit']==1000
        assert gateway_config['connectors']['spanmetrics']['exclude_dimensions']==['span.name','collector.instance.id']
        log_metric_statement=gateway_config['processors']['transform/log_count']['log_statements'][0]
        assert log_metric_statement.startswith('keep_keys(resource.attributes, [')
        assert 'k8s.pod.uid' not in log_metric_statement
        pod_scrape,service_scrape=gateway_config['receivers']['prometheus']['config']['scrape_configs']
        assert [pod_scrape['kubernetes_sd_configs'][0]['role'],service_scrape['kubernetes_sd_configs'][0]['role']]==['pod','service']
        assert any('prometheus_io_scrape' in label for label in pod_scrape['relabel_configs'][0]['source_labels'])
        assert any('prometheus_io_scrape' in label for label in service_scrape['relabel_configs'][0]['source_labels'])
        auth_env=next(env for env in gateway_deploy['spec']['template']['spec']['containers'][0]['env'] if env['name']=='TELEMETRY_EXPORTER_AUTHORIZATION')
        assert auth_env['valueFrom']['secretKeyRef']=={'name':'clickstack-auth','key':'api-key'}
        assert 'clickstack-auth' not in str(gateway_config) and 'api-key' not in str(gateway_config)
        for backend in ('victoria','grafana'):
            values=read(standalone_root/f'examples/{backend}-values.yaml')
            docs=render('telemetry-agent-standalone',values,minor,'standalone-telemetry-'+backend)
            output=next(yaml.safe_load(d['data']['relay']) for d in has(docs,'ConfigMap') if 'prometheus' in yaml.safe_load(d['data']['relay']).get('receivers',{}))
            assert output['service']['pipelines']['traces']['exporters']==[f'otlp_http/{backend}','spanmetrics']
            secret=next(env['valueFrom']['secretKeyRef'] for env in next(d for d in has(docs,'Deployment') if d['metadata']['name']==f'standalone-telemetry-{backend}-telemetry-gateway')['spec']['template']['spec']['containers'][0]['env'] if env['name']=='TELEMETRY_EXPORTER_AUTHORIZATION')
            assert secret['name']==f'{backend}-auth'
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
            if chart=='telemetry-agent':path=resolve_chart('telemetry-agent',CHART_PATHS)/'examples/collector.yaml'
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
        fixtures=R/'tests/fixtures/bundles'
        for name in ('management','workload','standalone','production'):
            render_bundle(read(fixtures/f'{name}.yaml'),minor,'bundle-'+name)
        minimal=merge_values(read(fixtures/'minimal.yaml'),read(R/'tests/fixtures/minimal-consumer.values.yaml'))
        render_bundle(minimal,minor,'bundle-minimal')
        for overlay in ('minimal-single-node','minimal-public-cloudflare','minimal-delivery-identity'):
            values=merge_values(minimal,read(fixtures/f'{overlay}.yaml'))
            if overlay == 'minimal-public-cloudflare':
                set_path(values,'cloudflared.tunnel.id','11111111-2222-4333-8444-555555555555')
                set_path(values,'cloudflared.tunnel.existingSecret','tunnel-credentials')
                set_path(values,'cloudflared.origin.serverName','edge.example.invalid')
                set_path(values,'cloudflared.hostnames',['app.example.invalid'])
            render_bundle(values,minor,'bundle-'+overlay)
    print('Offline renders passed')

if __name__=='__main__':main()
