#!/usr/bin/env python3
"""Exercise actual API admission, without deploying Pods or contacting a real cluster.

Run only against the disposable CI/envtest cluster. The caller applies rendered
security baseline first. Requires HTTPRoute CRD to test routes. Every workload
request uses server-side dry-run; this script creates one ephemeral namespace/SA.
"""
import argparse
import copy
import json
import os
import subprocess
import time

parser = argparse.ArgumentParser()
parser.add_argument('--kubectl', default=os.environ.get('KUBECTL', 'kubectl'))
parser.add_argument('--namespace', default='security-admission-test')
parser.add_argument('--prefix', default='platform.example.org')
parser.add_argument('--require-routes', action='store_true')
parser.add_argument('--rbac-namespace', default='')
args = parser.parse_args()

def kubectl(*cmd, document=None, check=True):
    result = subprocess.run([args.kubectl, *cmd], text=True,
        input=json.dumps(document) if document else None, capture_output=True)
    if check and result.returncode:
        raise RuntimeError(result.stderr)
    return result

ns = {'apiVersion':'v1', 'kind':'Namespace', 'metadata':{
    'name':args.namespace, 'labels':{
        args.prefix+'/security-profile':'workload',
        args.prefix+'/gateway-private':'true',
        args.prefix+'/gateway-public':'false',
        args.prefix+'/user-namespaces':'disabled',
        'pod-security.kubernetes.io/enforce':'restricted',
        'pod-security.kubernetes.io/enforce-version':'v1.34'}}}
kubectl('apply','-f','-',document=ns)
kubectl('apply','-f','-',document={'apiVersion':'v1','kind':'ServiceAccount',
    'metadata':{'name':'default','namespace':args.namespace},'automountServiceAccountToken':False})

# Let admission's policy informer observe the newly applied resources.
time.sleep(1)
policies=json.loads(kubectl('get','validatingadmissionpolicies','-o','json').stdout)['items']
selected=[p for p in policies if p['metadata']['name'].endswith(('-workload-pods','-workload-services','-workload-routes'))]
if len(selected) != 3:
    raise RuntimeError('Expected all three baseline ValidatingAdmissionPolicies')
for p in selected:
    warnings=p.get('status',{}).get('typeChecking',{}).get('expressionWarnings',[])
    if warnings:
        raise RuntimeError(json.dumps({'policy':p['metadata']['name'],'typeChecking':warnings}))

results=[]
def case(name, document, allowed, message=None):
    doc=copy.deepcopy(document)
    doc['metadata']['name']='probe-'+str(len(results))
    doc['metadata']['namespace']=args.namespace
    result=kubectl('create','--dry-run=server','-f','-',document=doc,check=False)
    passed=(result.returncode==0) == allowed
    if message and not allowed:
        passed = passed and message in result.stderr
    results.append({'case':name,'expected':'allow' if allowed else 'deny','passed':passed})
    if not passed:
        raise RuntimeError(f'{name}: expected {allowed}; {result.stdout} {result.stderr}')

pod={'apiVersion':'v1','kind':'Pod','metadata':{'name':'probe'},'spec':{
 'automountServiceAccountToken':False,
 'securityContext':{'runAsNonRoot':True,'runAsUser':1000,'seccompProfile':{'type':'RuntimeDefault'}},
 'containers':[{'name':'app','image':'registry.k8s.io/pause:3.10',
   'securityContext':{'readOnlyRootFilesystem':True,'allowPrivilegeEscalation':False,'capabilities':{'drop':['ALL']}},
   'resources':{'requests':{'cpu':'100m','memory':'128Mi'},'limits':{'cpu':'1','memory':'512Mi'}}}]}}
case('restricted workload',pod,True)
p=copy.deepcopy(pod);p['spec']['containers'][0]['securityContext']['readOnlyRootFilesystem']=False
case('writable root filesystem',p,False,'readOnlyRootFilesystem')
p=copy.deepcopy(pod);p['spec']['automountServiceAccountToken']=True
case('automounted API token',p,False,'automountServiceAccountToken')
p=copy.deepcopy(pod);p['spec']['volumes']=[{'name':'token','projected':{'sources':[{'serviceAccountToken':{'path':'token'}}]}}]
case('explicit projected API token',p,False,'Projected Kubernetes API tokens')
p=copy.deepcopy(pod);p['spec']['containers'][0]['resources'].pop('limits')
case('missing limits',p,False,'requests and limits')
p=copy.deepcopy(pod);p['spec']['containers'][0]['securityContext']['privileged']=True
case('privileged Pod',p,False,'privileged')
p=copy.deepcopy(pod);p['spec']['hostNetwork']=True
case('host networking rejected by PSA',p,False,'PodSecurity')
p=copy.deepcopy(pod);p['spec']['securityContext']['runAsNonRoot']=False;p['spec']['hostUsers']=False
case('non-root even with user namespaces',p,False,'runAsNonRoot')

service={'apiVersion':'v1','kind':'Service','metadata':{'name':'probe'},'spec':{
 'type':'ClusterIP','selector':{'app':'probe'},'ports':[{'port':80,'targetPort':8080}]}}
case('internal ClusterIP Service',service,True)
for kind in ('NodePort','LoadBalancer'):
 s=copy.deepcopy(service);s['spec']['type']=kind
 case(kind+' exposure',s,False,'must use ClusterIP')
s=copy.deepcopy(service);s['spec']['externalIPs']=['192.0.2.10']
case('external IP bypass',s,False,'externalIPs')
s=copy.deepcopy(service);s['spec'].pop('selector')
case('selectorless Service',s,False,'must select local Pods')
s=copy.deepcopy(service);s['metadata']['annotations']={'tailscale.com/expose':'true'}
case('Tailscale exposure bypass',s,False,'Tailscale exposure')
s=copy.deepcopy(service);s['spec'].update(type='ExternalName',externalName='external.example.test')
case('ExternalName bypass',s,False,'must use ClusterIP')

kubectl('label','namespace',args.namespace,args.prefix+'/user-namespaces=required','--overwrite')
case('user namespaces explicitly required',pod,False,'hostUsers false')
p=copy.deepcopy(pod);p['spec']['hostUsers']=False
case('isolated user namespace',p,True)

routes=kubectl('get','crd','httproutes.gateway.networking.k8s.io',check=False).returncode==0
if routes:
 route={'apiVersion':'gateway.networking.k8s.io/v1','kind':'HTTPRoute','metadata':{'name':'probe'},'spec':{
  'parentRefs':[{'name':'private','namespace':'networking','sectionName':'https'}],
  'hostnames':['app.example.test'],
  'rules':[{'backendRefs':[{'name':'app','port':8080}]}]}}
 case('private Gateway local backend',route,True)
 r=copy.deepcopy(route);r['spec']['parentRefs'][0]['name']='public'
 case('public Gateway without namespace grant',r,False,'permitted platform Gateway')
 r=copy.deepcopy(route);r['spec']['parentRefs'][0]['name']='other'
 case('arbitrary Gateway parent',r,False,'permitted platform Gateway')
 r=copy.deepcopy(route);r['spec']['rules'][0]['backendRefs'][0]['namespace']='access'
 case('cross namespace backend',r,False,'same namespace')
 r=copy.deepcopy(route);r['spec']['rules'][0]['filters']=[{'type':'RequestMirror','requestMirror':{'backendRef':{'name':'leak','port':80}}}]
 case('traffic mirroring',r,False,'Traffic mirroring')
elif args.require_routes:
 raise RuntimeError('HTTPRoute CRD is required for this run')
else:
 results.append({'case':'HTTPRoute admission','skipped':'CRD not installed'})

if args.rbac_namespace:
    # This namespace must come from the rendered tenants fixture with the group
    # tenant-developers; impersonation checks real API RBAC authorization.
    for verb, resource, allowed in [
        ('create','deployments',True), ('get','httproutes.gateway.networking.k8s.io',True),
        ('create','httproutes.gateway.networking.k8s.io',False),
        ('patch','namespaces',False), ('get','secrets',False),
        ('patch','networkpolicies.networking.k8s.io',False),
        ('create','endpointslices.discovery.k8s.io',False),
        ('create','serviceaccounts/token',False)]:
        result=kubectl('auth','can-i',verb,resource,'-n',args.rbac_namespace,
            '--as=tenant-admission-test','--as-group=tenant-developers',
            '--as-group=system:authenticated',check=False)
        passed=(result.stdout.strip()=='yes')==allowed
        results.append({'case':f'RBAC {verb} {resource}','expected':'allow' if allowed else 'deny','passed':passed})
        if not passed:
            raise RuntimeError(f'RBAC {verb} {resource}: {result.stdout} {result.stderr}')
print(json.dumps({'results':results,'admissionCasesPassed':sum(r.get('passed',False) for r in results)},indent=2))
