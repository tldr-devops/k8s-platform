#!/usr/bin/env python3
"""Disposable cluster Kafka write/read + restart; tests real TLS/SCRAM client access."""
import argparse,base64,json,subprocess,time
p=argparse.ArgumentParser();p.add_argument('--context',required=True);a=p.parse_args()
if a.context!='kind-platform-ci':p.error('Only the disposable kind-platform-ci context is allowed')
k=['kubectl','--context',a.context,'-n','platform-ci-data']
def kub(*args):return subprocess.check_output(k+list(args),text=True,timeout=45)
def eventually(fn,what,timeout=600):
 end=time.monotonic()+timeout
 while time.monotonic()<end:
  try:
   val=fn()
   if val:return val
  except (subprocess.SubprocessError,KeyError,ValueError):pass
  time.sleep(5)
 raise RuntimeError(what+' timed out')
subprocess.run(k+['wait','--for=condition=Ready','kafka/ci-kafka','--timeout=600s'],check=True)
subprocess.run(k+['wait','--for=condition=Ready','kafkauser/ci-client','--timeout=300s'],check=True)
secret=lambda n,key:base64.b64decode(json.loads(kub('get','secret',n,'-o','json'))['data'][key]).decode()
pw=secret('ci-client','password');ca=secret('ci-kafka-cluster-ca-cert','ca.crt')
props='security.protocol=SASL_SSL\nsasl.mechanism=SCRAM-SHA-512\nsasl.jaas.config=org.apache.kafka.common.security.scram.ScramLoginModule required username="ci-client" password="'+pw.replace('\\','\\\\').replace('"','\\"')+'";\nssl.truststore.type=PEM\nssl.truststore.location=/tmp/platform-ci-ca.pem\n'
def broker():
 pods=json.loads(kub('get','pods','-l','strimzi.io/cluster=ci-kafka,strimzi.io/pool-name=ci-kafka-brokers','-o','json'))['items'];return next((x for x in pods if any(c['type']=='Ready' and c['status']=='True' for c in x.get('status',{}).get('conditions',[]))),None)
def run(pod,script,stdin=None,timeout=45):
 return subprocess.run(k+['exec','-i',pod,'-c','kafka','--','sh','-ec',script],input=stdin,text=True,capture_output=True,timeout=timeout,check=True).stdout
def config(pod):
 run(pod,'umask 077; cat > /tmp/platform-ci-ca.pem',ca);run(pod,'umask 077; cat > /tmp/platform-ci-client.properties',props)
pod=eventually(broker,'Kafka broker ready');name=pod['metadata']['name'];uid=pod['metadata']['uid'];config(name)
server='ci-kafka-kafka-bootstrap:9093';cfg='/tmp/platform-ci-client.properties'
# Topic operator creates topic explicitly; no cluster-wide create grant needed.
topic={'apiVersion':'kafka.strimzi.io/v1','kind':'KafkaTopic','metadata':{'name':'ci-sentinel','labels':{'strimzi.io/cluster':'ci-kafka'}},'spec':{'partitions':1,'replicas':1,'config':{'min.insync.replicas':1}}}
subprocess.run(k+['apply','-f','-'],input=json.dumps(topic),text=True,check=True)
subprocess.run(k+['wait','--for=condition=Ready','kafkatopic/ci-sentinel','--timeout=300s'],check=True)
run(name,f'/opt/kafka/bin/kafka-console-producer.sh --bootstrap-server {server} --topic ci-sentinel --producer.config {cfg} --producer-property acks=all --producer-property enable.idempotence=false', 'persistent-ci-sentinel\n',120)
kub('delete','pod',name,'--wait=false')
new=eventually(lambda:(x if (x:=broker()) and x['metadata']['uid']!=uid else None),'Kafka broker recreated');name=new['metadata']['name'];config(name)
result=eventually(lambda:run(name,f'/opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server {server} --topic ci-sentinel --group ci-after-restart --from-beginning --max-messages 1 --timeout-ms 15000 --consumer.config {cfg}',timeout=45),'Kafka data survives restart')
assert 'persistent-ci-sentinel' in result
run(name,'rm -f /tmp/platform-ci-ca.pem /tmp/platform-ci-client.properties')
print('Kafka message survives broker recreation')
