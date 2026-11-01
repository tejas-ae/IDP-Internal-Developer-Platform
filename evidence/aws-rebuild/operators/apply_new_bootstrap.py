"""Apply the exact isolated bootstrap once; retain uncertain responses."""
import os,json,hashlib,subprocess,fcntl
from pathlib import Path
from datetime import UTC,datetime,timedelta
import boto3
from botocore.config import Config
from platform_core.cloud_bootstrap import ROOT,ADDRESSES
os.umask(0o077)
base=ROOT/'.local/accounts/idp-new';review=json.loads((base/'review.json').read_text());context=json.loads((base/'context.json').read_text())
lock=os.open(base/'bootstrap-operation.lock',os.O_RDWR|os.O_CREAT,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
assert not (base/'bootstrap-apply-dispatched.json').exists(),'Consumed apply must be reconciled, never resent'
assert datetime.now(UTC)-datetime.fromisoformat(review['observed_at'])<=timedelta(minutes=30)
assert hashlib.sha256((base/'bootstrap.tfplan').read_bytes()).hexdigest()==review['plan_sha256']
assert {v['address'] for v in review['changes']}==ADDRESSES and len(review['changes'])==6 and all(v['actions']==['create'] for v in review['changes'])
plan=json.loads((base/'plan.json').read_text());assert plan['variables']['account_id']['value']==context['account_id']
old_files=[ROOT/'.local/cloud/context.json',ROOT/'.local/cloud/bootstrap.tfvars.json',ROOT/'.local/terraform/bootstrap.tfstate']
old_hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in old_files if p.exists()}
assert json.loads(old_files[0].read_text())['account_id']!=context['account_id']
for p,d in review['source_hashes'].items():assert hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==d
s=boto3.Session(profile_name='idp-new',region_name='us-east-1');c=s.client('sts',config=Config(retries={'total_max_attempts':1},proxies={},connect_timeout=3,read_timeout=8))
try:who=c.get_caller_identity()
finally:c.close()
assert who['Account']==context['account_id'] and who['Arn']==context['principal_arn'] and ':user/' in who['Arn']
def save(name,data):
 p=base/name;raw=data if isinstance(data,bytes) else (json.dumps(data,indent=2)+'\n').encode();fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'wb') as h:h.write(raw);h.flush();os.fsync(h.fileno())
env={k:v for k,v in os.environ.items() if k in {'PATH','HOME','TMPDIR','LANG','LC_ALL','SSL_CERT_FILE'}}
env.update(AWS_PROFILE='idp-new',AWS_DEFAULT_REGION='us-east-1',AWS_REGION='us-east-1',AWS_EC2_METADATA_DISABLED='true',TF_DATA_DIR=str(base/'terraform-data/bootstrap'),TF_WORKSPACE='default',TF_CLI_CONFIG_FILE=str(base/'terraform.rc'),TF_IN_AUTOMATION='true',CHECKPOINT_DISABLE='1')
start=datetime.now(UTC);save('bootstrap-apply-dispatched.json',{'started_at':start.isoformat(),'plan_sha256':review['plan_sha256'],'scope':'Only six reviewed new-account bootstrap creates','account_id':context['account_id'],'old_state_hashes':old_hashes})
try:
 p=subprocess.run(['terraform','-chdir=infra/bootstrap','apply','-input=false','-no-color',str(base/'bootstrap.tfplan')],cwd=ROOT,env=env,capture_output=True,timeout=180)
 save('apply.stdout',p.stdout);save('apply.stderr',p.stderr)
 for fn,d in old_hashes.items():assert hashlib.sha256(Path(fn).read_bytes()).hexdigest()==d
 result={'finished_at':datetime.now(UTC).isoformat(),'exit_code':p.returncode,'elapsed_seconds':(datetime.now(UTC)-start).total_seconds(),'old_state_unchanged':True,'plan_sha256':review['plan_sha256'],'status':'terraform_returned_success' if p.returncode==0 else 'stopped_reconcile_required'}
 save('bootstrap-apply-result.json',result);print(json.dumps(result));raise SystemExit(p.returncode)
except subprocess.TimeoutExpired:
 save('bootstrap-apply-unknown.json',{'observed_at':datetime.now(UTC).isoformat(),'status':'unknown_timeout_do_not_retry'})
 print(json.dumps({'status':'unknown_timeout_do_not_retry'}));raise SystemExit(2)
