"""Prepare an isolated new-account bootstrap plan. No apply capability."""
import os,json,hashlib,subprocess,secrets
from pathlib import Path
from datetime import UTC,datetime,timedelta
import boto3
from botocore.config import Config
from platform_core.cloud_bootstrap import ROOT,ADDRESSES
os.umask(0o077)
old_paths=[ROOT/'.local/cloud/context.json',ROOT/'.local/cloud/bootstrap.tfvars.json',ROOT/'.local/terraform/bootstrap.tfstate']
old_hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in old_paths if p.is_file()}
old=json.loads(old_paths[0].read_text()); original=json.loads(old_paths[1].read_text())
previous=json.loads((ROOT/'.local/ci/account-migration/20261101T210412Z/new-account-readiness.json').read_text())
expected=previous['identity']
s=boto3.Session(profile_name='idp-new',region_name='us-east-1')
c=s.client('sts',config=Config(retries={'total_max_attempts':1},proxies={},connect_timeout=3,read_timeout=8))
try:who=c.get_caller_identity()
finally:c.close()
assert who['Account']==expected['Account']!=old['account_id'] and who['Arn']==expected['Arn'] and ':user/' in who['Arn']
base=ROOT/'.local/accounts/idp-new'
assert not base.exists(),'Preserve previous preparation rather than overwrite'
base.mkdir(parents=True,mode=0o700)
def save(name,data):
 p=base/name;p.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
 raw=data if isinstance(data,bytes) else (json.dumps(data,indent=2)+'\n').encode()
 fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'wb') as h:h.write(raw)
context={'account_id':who['Account'],'principal_arn':who['Arn'],'principal_type':'user','profile':'idp-new','region':'us-east-1'}
inputs={'account_id':who['Account'],'region':'us-east-1','state_bucket_name':'idp-state-'+secrets.token_hex(8),'owner':original['owner'],'expires_at':(datetime.now(UTC)+timedelta(days=2)).strftime('%Y-%m-%dT%H:%M:%SZ')}
save('context.json',context);save('bootstrap.tfvars.json',inputs)
source={}
for folder in [ROOT/'infra/bootstrap',ROOT/'infra/modules/state-access']:
 for p in folder.iterdir():
  if p.is_file() and (p.suffix=='.tf' or p.name=='.terraform.lock.hcl'):source[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
save('source-hashes.json',source)
mirror=ROOT/'infra/bootstrap/.terraform/providers'
cli='provider_installation {\n filesystem_mirror {\n  path = '+json.dumps(str(mirror))+'\n  include = ["registry.terraform.io/hashicorp/aws"]\n }\n}\n'
save('terraform.rc',cli.encode())
state=base/'terraform/bootstrap.tfstate';state.parent.mkdir(mode=0o700)
env={k:v for k,v in os.environ.items() if k in {'PATH','HOME','TMPDIR','LANG','LC_ALL','SSL_CERT_FILE'}}
env.update(AWS_PROFILE='idp-new',AWS_DEFAULT_REGION='us-east-1',AWS_REGION='us-east-1',AWS_EC2_METADATA_DISABLED='true',TF_DATA_DIR=str(base/'terraform-data/bootstrap'),TF_WORKSPACE='default',TF_CLI_CONFIG_FILE=str(base/'terraform.rc'),TF_IN_AUTOMATION='true',CHECKPOINT_DISABLE='1')
commands=[('init',['init','-input=false','-lockfile=readonly','-reconfigure','-backend-config=path='+str(state)]),('plan',['plan','-input=false','-no-color','-lock-timeout=0s','-var-file='+str(base/'bootstrap.tfvars.json'),'-out='+str(base/'bootstrap.tfplan')])]
for name,args in commands:
 result=subprocess.run(['terraform','-chdir=infra/bootstrap',*args],cwd=ROOT,env=env,capture_output=True,timeout=180)
 save(name+'.stdout',result.stdout);save(name+'.stderr',result.stderr)
 if result.returncode:print(json.dumps({'status':'stopped','step':name,'exit':result.returncode,'private_logs':str(base.relative_to(ROOT)),'cloud_writes':0}));raise SystemExit(2)
result=subprocess.run(['terraform','-chdir=infra/bootstrap','show','-json',str(base/'bootstrap.tfplan')],cwd=ROOT,env=env,capture_output=True,timeout=60)
save('plan.json',result.stdout);save('show.stderr',result.stderr);assert result.returncode==0
plan=json.loads(result.stdout)
changes=[{'address':v['address'],'actions':v['change']['actions']} for v in plan['resource_changes'] if v['change']['actions']!=['no-op']]
assert {v['address'] for v in changes}==ADDRESSES and len(changes)==6 and all(v['actions']==['create'] for v in changes)
assert plan['variables']['account_id']['value']==who['Account']
for rel,digest in source.items():assert hashlib.sha256((ROOT/rel).read_bytes()).hexdigest()==digest
for rel,digest in old_hashes.items():assert hashlib.sha256(Path(rel).read_bytes()).hexdigest()==digest
review={'observed_at':datetime.now(UTC).isoformat(),'classification':'Read-only new-account bootstrap plan; not applied','profile':'idp-new','region':'us-east-1','account_matches_verified_identity':True,'terraform_version':plan['terraform_version'],'changes':changes,'plan_sha256':hashlib.sha256((base/'bootstrap.tfplan').read_bytes()).hexdigest(),'source_hashes':source,'old_context_and_state_unchanged':True,'isolated_local_state_path':str(state),'review_deadline_is_tag_only':True,'cloud_writes':0,'shared_teardown':False}
save('review.json',review)
print(json.dumps({'status':'plan_ready','new_account_verified':True,'create':6,'update':0,'delete':0,'old_state_unchanged':True,'plan_sha256':review['plan_sha256'],'private_review':str((base/'review.json').relative_to(ROOT)),'cloud_writes':0}))
