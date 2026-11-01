"""Prepare the new account's foundation plan; never apply it."""
import os,json,subprocess,hashlib
from pathlib import Path
from datetime import UTC,datetime,timedelta
import boto3
from botocore.config import Config
from platform_core.cloud_bootstrap import ROOT
from platform_core.cloud_foundation import validate_scope,validate_inputs
os.umask(0o077)
base=ROOT/'.local/accounts/idp-new';context=json.loads((base/'context.json').read_text());bootstrap=json.loads((base/'bootstrap.tfvars.json').read_text())
assert not (base/'foundation-plan-review.json').exists()
address=json.loads((base/'operator-address.json').read_text());assert address['single_address_agrees'] and len(set(address['addresses']))==1 and datetime.now(UTC)-datetime.fromisoformat(address['observed_at'])<timedelta(minutes=15)
preflight=json.loads((base/'regional-preflight.json').read_text());addons=json.loads((base/'addon-selection.json').read_text())
state=json.loads((base/'terraform/bootstrap.tfstate').read_text());backend=state['outputs']['foundation_backend']['value']
assert backend['bucket']==bootstrap['state_bucket_name'] and backend['allowed_account_ids']==[context['account_id']] and backend['encrypt'] and backend['use_lockfile']
inputs={**bootstrap,'operator_principal_arn':context['principal_arn'],'operator_cidrs':[address['addresses'][0]+'/32'],'zone_ids':['use1-az1','use1-az2'],'vpc_cidr':'10.42.0.0/16','kubernetes_version':'1.36','node_ami_release':preflight['results']['node_ami_release']['data']['Parameter']['Value'],'addon_versions':{n:v for n,v,why in addons['selection']},'system_addons_enabled':False}
validate_inputs(inputs)
s=boto3.Session(profile_name='idp-new',region_name='us-east-1');c=s.client('sts',config=Config(retries={'total_max_attempts':1},proxies={},connect_timeout=3,read_timeout=8))
try:who=c.get_caller_identity()
finally:c.close()
assert who['Account']==context['account_id'] and who['Arn']==context['principal_arn']
old_paths=[ROOT/'.local/cloud/context.json',ROOT/'.local/cloud/bootstrap.tfvars.json',ROOT/'.local/cloud/foundation.tfvars.json',ROOT/'.local/terraform/bootstrap.tfstate']
old_hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in old_paths if p.is_file()}
def save(name,data):
 raw=data if isinstance(data,bytes) else (json.dumps(data,indent=2)+'\n').encode();fd=os.open(base/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'wb') as h:h.write(raw)
save('foundation.tfvars.json',inputs)
save('foundation.backend.hcl',''.join(k+' = '+json.dumps(v)+'\n' for k,v in backend.items()).encode())
source={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'infra/foundation').iterdir() if p.is_file() and (p.suffix=='.tf' or p.name=='.terraform.lock.hcl')}
env={k:v for k,v in os.environ.items() if k in {'PATH','HOME','TMPDIR','LANG','LC_ALL','SSL_CERT_FILE'}}
env.update(AWS_PROFILE='idp-new',AWS_DEFAULT_REGION='us-east-1',AWS_REGION='us-east-1',AWS_EC2_METADATA_DISABLED='true',TF_DATA_DIR=str(base/'terraform-data/foundation'),TF_WORKSPACE='default',TF_CLI_CONFIG_FILE=str(base/'terraform.rc'),TF_IN_AUTOMATION='true',CHECKPOINT_DISABLE='1')
for name,args in [('foundation-init',['init','-input=false','-lockfile=readonly','-reconfigure','-backend-config='+str(base/'foundation.backend.hcl')]),('foundation-plan',['plan','-input=false','-no-color','-lock=false','-var-file='+str(base/'foundation.tfvars.json'),'-out='+str(base/'foundation.tfplan')])]:
 p=subprocess.run(['terraform','-chdir=infra/foundation',*args],cwd=ROOT,env=env,capture_output=True,timeout=180)
 save(name+'.stdout',p.stdout);save(name+'.stderr',p.stderr)
 if p.returncode:print(json.dumps({'status':'stopped','step':name,'exit':p.returncode,'cloud_writes':0}));raise SystemExit(2)
p=subprocess.run(['terraform','-chdir=infra/foundation','show','-json',str(base/'foundation.tfplan')],cwd=ROOT,env=env,capture_output=True,timeout=60);save('foundation-plan.json',p.stdout);save('foundation-show.stderr',p.stderr);assert p.returncode==0
plan=json.loads(p.stdout)
changes=[{'address':v['address'],'actions':v['change']['actions']} for v in plan.get('resource_changes',[]) if v['mode']=='managed']
validate_scope(changes)
assert all(v['actions']==['create'] for v in changes)
assert plan['variables']['account_id']['value']==context['account_id']
assert plan['planned_values']['outputs']['foundation']['value']['cluster_name']=='idp-development' if 'foundation' in plan['planned_values']['outputs'] else True
for rel,d in source.items():assert hashlib.sha256((ROOT/rel).read_bytes()).hexdigest()==d
for rel,d in old_hashes.items():assert hashlib.sha256(Path(rel).read_bytes()).hexdigest()==d
review={'observed_at':datetime.now(UTC).isoformat(),'classification':'Initial new-account EKS foundation plan, not applied','profile':'idp-new','region':'us-east-1','plan_sha256':hashlib.sha256((base/'foundation.tfplan').read_bytes()).hexdigest(),'changes':changes,'source_hashes':source,'private_inputs_sha256':hashlib.sha256((base/'foundation.tfvars.json').read_bytes()).hexdigest(),'backend_sha256':hashlib.sha256((base/'foundation.backend.hcl').read_bytes()).hexdigest(),'operator_access':'single observed public IPv4 /32','logs_exported':False,'system_addons_enabled':False,'old_state_unchanged':True,'cloud_writes':0,'plan_only_exclusive_precreation_no_lockfile_write':True}
save('foundation-plan-review.json',review)
print(json.dumps({'status':'foundation_plan_ready','create':len(changes),'update':0,'delete':0,'plan_sha256':review['plan_sha256'],'operator_access':'single verified /32','old_state_unchanged':True,'foundation_applied':False}))
