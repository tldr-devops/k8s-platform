#!/usr/bin/env python3
"""Disposable-cluster RabbitMQ persistent queue smoke test. No external exposure."""
import argparse, base64, json, subprocess, time, urllib.request, urllib.error, socket
p=argparse.ArgumentParser();p.add_argument('--context',required=True);a=p.parse_args()
if a.context!='kind-platform-ci':p.error('Only the disposable kind-platform-ci context is allowed')
k=['kubectl','--context',a.context,'-n','platform-ci-data']
def kub(*args):return subprocess.check_output(k+list(args),text=True,timeout=45)
def eventually(fn,what,seconds=480):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  try:
   val=fn()
   if val:return val
  except (subprocess.SubprocessError, OSError, urllib.error.URLError, ValueError, KeyError):pass
  time.sleep(5)
 raise RuntimeError(what+' timed out')
subprocess.run(k+['wait','--for=condition=AllReplicasReady','rabbitmqcluster/ci-rabbit','--timeout=480s'],check=True)
sec=json.loads(kub('get','secret','ci-rabbit-default-user','-o','json'))['data']; token=base64.b64encode(base64.b64decode(sec['username'])+b':'+base64.b64decode(sec['password'])).decode()
def management():
 with socket.socket() as s:s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
 proc=subprocess.Popen(k+['port-forward','svc/ci-rabbit',f'{port}:15672'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 def request(path,method='GET',body=None):
  req=urllib.request.Request(f'http://127.0.0.1:{port}/api/'+path,data=json.dumps(body).encode() if body is not None else None,headers={'Authorization':'Basic '+token,'Content-Type':'application/json'},method=method)
  with urllib.request.urlopen(req,timeout=5) as res:
   data=res.read(); return json.loads(data) if data else True
 return proc,request
proc,req=management()
try:
 eventually(lambda:req('overview'),'RabbitMQ API')
 req('queues/%2F/ci-sentinel','PUT',{'durable':True,'auto_delete':False,'arguments':{'x-queue-type':'quorum'}})
 result=req('exchanges/%2F/amq.default/publish','POST',{'properties':{'delivery_mode':2},'routing_key':'ci-sentinel','payload':'persistent-ci-sentinel','payload_encoding':'string'})
 assert result.get('routed')
 eventually(lambda:req('queues/%2F/ci-sentinel').get('messages_ready')==1,'message persisted')
finally:proc.terminate();proc.wait(timeout=10)
stateful=json.loads(kub('get','statefulsets','-l','app.kubernetes.io/name=ci-rabbit','-o','json'))['items'];assert stateful,'No RabbitMQ StatefulSet'
pod=stateful[0]['metadata']['name']+'-0';uid=json.loads(kub('get','pod',pod,'-o','json'))['metadata']['uid'];kub('delete','pod',pod,'--wait=false')
def recreated():
 obj=json.loads(kub('get','pod',pod,'-o','json'));return obj['metadata']['uid']!=uid and any(x['type']=='Ready' and x['status']=='True' for x in obj.get('status',{}).get('conditions',[]))
eventually(recreated,'broker recreated')
proc,req=management()
try:
 eventually(lambda:req('overview'),'restarted broker API')
 result=eventually(lambda:req('queues/%2F/ci-sentinel/get','POST',{'count':1,'ackmode':'ack_requeue_false','encoding':'auto','truncate':10000}),'read persisted message')
 assert result[0]['payload']=='persistent-ci-sentinel',result
finally:proc.terminate();proc.wait(timeout=10)
print('RabbitMQ persistent queue survives broker restart')
