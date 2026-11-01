"""Install reviewed system policies, then activate only CoreDNS and EBS."""
import os,json,hashlib,subprocess,fcntl,time,ipaddress
from pathlib import Path
from datetime import UTC,datetime
from concurrent.futures import ThreadPoolExecutor
import boto3
from botocore.config import Config
from platform_core.cloud_bootstrap import ROOT
from platform_core.cloud_foundation import validate_scope,validate_inputs
from platform_core.cloud_system_network import validate_policy_objects
os.umask(0o077)
base=ROOT/'.local/accounts/idp-new';context=json.loads((base/'context.json').read_text());inputs=json.loads((base/'foundation.tfvars.json').read_text());manifest=ROOT/'deploy/aws/system-network.json'
initial=[p for p in sorted((base/'foundation-windows').iterdir()) if (p/'verification-summary.json').is_file()][-1]
assert json.loads((initial/'verification-summary.json').read_text())['success']
lock=os.open(base/'foundation-operation.lock',os.O_RDWR|os.O_CREAT,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
window=base/'system-addons-window';assert not window.exists(),'Existing attempt must be reconciled, not reset';window.mkdir(mode=0o700)
def save(name,data):
 raw=data if isinstance(data,bytes) else (json.dumps(data,indent=2,default=str)+'\n').encode();fd=os.open(window/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'wb') as h:h.write(raw);h.flush();os.fsync(h.fileno())
s=boto3.Session(profile_name='idp-new',region_name='us-east-1')
def call(service,method,**kwargs):
 c=s.client(service,config=Config(retries={'total_max_attempts':1},proxies={},connect_timeout=3,read_timeout=8))
 try:return getattr(c,method)(**kwargs)
 finally:c.close()
who=call('sts','get_caller_identity');assert who['Account']==context['account_id'] and who['Arn']==context['principal_arn']
cluster=call('eks','describe_cluster',name='idp-development')['cluster'];prior=json.loads((initial/'native-foundation-readback.json').read_text())['cluster'];assert cluster['status']=='ACTIVE' and cluster['arn']==prior['arn'] and str(cluster['createdAt'])==prior['createdAt']
kube=json.loads((base/'kubeconfig').read_text());assert kube['current-context']=='idp-new-development' and kube['clusters'][0]['cluster']['server']==cluster['endpoint'] and kube['clusters'][0]['cluster']['certificate-authority-data']==cluster['certificateAuthority']['data']
source_hashes={str(manifest.relative_to(ROOT)):hashlib.sha256(manifest.read_bytes()).hexdigest()}
assert subprocess.check_output(['git','show','HEAD:deploy/aws/system-network.json'],cwd=ROOT)==manifest.read_bytes()
for p in (ROOT/'infra/foundation').iterdir():
 if p.is_file() and (p.suffix=='.tf' or p.name=='.terraform.lock.hcl'):source_hashes[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
prefix=['kubectl','--kubeconfig',str(base/'kubeconfig'),'--context','idp-new-development','--request-timeout=20s']
def kubectl(name,args):
 p=subprocess.run(prefix+args,cwd=ROOT,env={k:v for k,v in os.environ.items() if k.lower() not in {'http_proxy','https_proxy','all_proxy'}},capture_output=True,timeout=60);save(name+'.stdout',p.stdout);save(name+'.stderr',p.stderr);assert p.returncode==0,'Kubernetes command stopped; inspect preserved private output';return p.stdout
expected=json.loads(manifest.read_text())['items'];observed=json.loads(kubectl('network-before',['get','networkpolicies','-n','kube-system','-o','json']))['items'];validate_policy_objects(expected,observed,allow_absent=True)
args=['apply','--server-side','--field-manager=idp-system-bootstrap','-f',str(manifest)]
kubectl('network-dry-run',args+['--dry-run=server'])
assert hashlib.sha256(manifest.read_bytes()).hexdigest()==source_hashes[str(manifest.relative_to(ROOT))]
save('network-apply-dispatched.json',{'started_at':datetime.now(UTC).isoformat(),'manifest_sha256':source_hashes[str(manifest.relative_to(ROOT))],'policy_names':[v['metadata']['name'] for v in expected],'scope':'Only the four existing reviewed kube-system NetworkPolicies','controller_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()})
kubectl('network-apply',args)
observed=json.loads(kubectl('network-after',['get','networkpolicies','-n','kube-system','-o','json']))['items'];validate_policy_objects(expected,observed)
save('network-policy-verification.json',{'observed_at':datetime.now(UTC).isoformat(),'exact_policy_content_verified':True,'policy_count':len(expected),'pod_traffic_enforcement_verified':False})
inputs['system_addons_enabled']=True;validate_inputs(inputs,operation='system-addons');save('foundation.tfvars.json',inputs)
env={k:v for k,v in os.environ.items() if k in {'PATH','HOME','TMPDIR','LANG','LC_ALL','SSL_CERT_FILE'}}
env.update(AWS_PROFILE='idp-new',AWS_DEFAULT_REGION='us-east-1',AWS_REGION='us-east-1',AWS_EC2_METADATA_DISABLED='true',TF_DATA_DIR=str(base/'terraform-data/foundation'),TF_WORKSPACE='default',TF_CLI_CONFIG_FILE=str(base/'terraform.rc'),TF_IN_AUTOMATION='true',CHECKPOINT_DISABLE='1')
planpath=window/'system-addons.tfplan'
p=subprocess.run(['terraform','-chdir=infra/foundation','plan','-input=false','-no-color','-lock-timeout=0s','-var-file='+str(window/'foundation.tfvars.json'),'-out='+str(planpath)],cwd=ROOT,env=env,capture_output=True,timeout=180);save('plan.stdout',p.stdout);save('plan.stderr',p.stderr);assert p.returncode==0
p=subprocess.run(['terraform','-chdir=infra/foundation','show','-json',str(planpath)],cwd=ROOT,env=env,capture_output=True,timeout=60);save('plan.json',p.stdout);save('show.stderr',p.stderr);assert p.returncode==0
plan=json.loads(p.stdout);changes=[{'address':v['address'],'actions':v['change']['actions']} for v in plan.get('resource_changes',[]) if v['mode']=='managed'];validate_scope(changes,operation='system-addons')
assert {v['address'] for v in changes if v['actions']!=['no-op']}=={'aws_eks_addon.dns[0]','aws_eks_addon.storage[0]'}
for v in changes:assert v['actions']==(['create'] if v['address'] in {'aws_eks_addon.dns[0]','aws_eks_addon.storage[0]'} else ['no-op'])
for p,d in source_hashes.items():assert hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==d
assert plan['variables']['account_id']['value']==context['account_id']
sha=hashlib.sha256(planpath.read_bytes()).hexdigest();save('review.json',{'observed_at':datetime.now(UTC).isoformat(),'changes':changes,'plan_sha256':sha,'source_hashes':source_hashes,'network_policies_verified':True})
save('apply-dispatched.json',{'started_at':datetime.now(UTC).isoformat(),'plan_sha256':sha,'scope':'Only two addon creates; other 50 managed resources unchanged','pid':os.getpid(),'controller_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()})
start=datetime.now(UTC)
with open(window/'apply.jsonl','xb',buffering=0) as out,open(window/'apply.stderr','xb',buffering=0) as err:
 child=subprocess.Popen(['terraform','-chdir=infra/foundation','apply','-json','-input=false',str(planpath)],cwd=ROOT,env=env,stdout=out,stderr=err);save('child-process.json',{'pid':child.pid})
 print(json.dumps({'status':'system_addons_apply_started','creates':2,'network_policies_verified':4}),flush=True)
 while child.poll() is None:
  print(json.dumps({'status':'system_addons_applying','elapsed_seconds':round((datetime.now(UTC)-start).total_seconds())}),flush=True);time.sleep(20)
save('apply-result.json',{'finished_at':datetime.now(UTC).isoformat(),'exit_code':child.returncode,'elapsed_seconds':(datetime.now(UTC)-start).total_seconds(),'plan_sha256':sha});print(json.dumps({'status':'system_addons_apply_returned','exit_code':child.returncode}),flush=True)
raise SystemExit(child.returncode)
