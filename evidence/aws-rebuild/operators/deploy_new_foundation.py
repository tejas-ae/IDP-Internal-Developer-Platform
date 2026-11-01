"""Refresh and execute one guarded initial foundation apply in the new account."""
import os,json,hashlib,subprocess,fcntl,time,ipaddress
from pathlib import Path
from datetime import UTC,datetime,timedelta
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import boto3
from botocore.config import Config
from platform_core.cloud_bootstrap import ROOT
from platform_core.cloud_foundation import validate_scope,validate_inputs
os.umask(0o077)
base=ROOT/'.local/accounts/idp-new';context=json.loads((base/'context.json').read_text());inputs=json.loads((base/'foundation.tfvars.json').read_text());oldreview=json.loads((base/'foundation-plan-review.json').read_text())
lock=os.open(base/'foundation-operation.lock',os.O_RDWR|os.O_CREAT,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
assert not list((base/'foundation-windows').glob('*/apply-dispatched.json')) if (base/'foundation-windows').exists() else True
costpath=sorted(base.glob('*-cost-estimate.json'))[-1];prices=json.loads(costpath.read_text());assert datetime.now(UTC)-datetime.fromisoformat(prices['observed_at'])<timedelta(minutes=30) and Decimal(prices['estimated_total_usd_per_day'])<=Decimal('8')
budgetpath=sorted(base.glob('*-budget-read.json'))[-1];budgets=json.loads(budgetpath.read_text());assert budgets['status']=='read' and datetime.now(UTC)-datetime.fromisoformat(budgets['observed_at'])<timedelta(minutes=30)
assert any(b['notifications'] and any(n['subscribers'] for n in b['notifications']) for b in budgets['budgets'])
for p,d in oldreview['source_hashes'].items():assert hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==d
validate_inputs(inputs)
old_paths=[ROOT/'.local/cloud/context.json',ROOT/'.local/cloud/bootstrap.tfvars.json',ROOT/'.local/cloud/foundation.tfvars.json',ROOT/'.local/terraform/bootstrap.tfstate']
oldhashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in old_paths if p.is_file()}
assert json.loads(old_paths[0].read_text())['account_id']!=context['account_id']
s=boto3.Session(profile_name='idp-new',region_name='us-east-1')
credentials=s.get_credentials().get_frozen_credentials();assert not credentials.token
credential_path=Path.home()/'.aws/credentials';credential_hash=hashlib.sha256(credential_path.read_bytes()).hexdigest()
def call(service,method,**kw):
 c=s.client(service,config=Config(retries={'total_max_attempts':1},proxies={},connect_timeout=3,read_timeout=8))
 try:return getattr(c,method)(**kw)
 finally:c.close()
def identity():
 assert hashlib.sha256(credential_path.read_bytes()).hexdigest()==credential_hash
 d=call('sts','get_caller_identity');assert d['Account']==context['account_id'] and d['Arn']==context['principal_arn']
identity()
def address(url):
 p=subprocess.run(['curl','-4','--noproxy','*','--fail','--silent','--show-error','--max-time','10',url],capture_output=True,timeout=12);assert p.returncode==0
 ip=ipaddress.ip_address(p.stdout.decode().strip());assert ip.version==4 and ip.is_global;return str(ip)
with ThreadPoolExecutor(max_workers=2) as pool:ips=list(pool.map(address,['https://checkip.amazonaws.com','https://ifconfig.me/ip']))
assert len(set(ips))==1 and inputs['operator_cidrs']==[ips[0]+'/32'],'Network changed; preserve the plan and review exact new access before proceeding'
clusters=call('eks','list_clusters');assert not clusters.get('nextToken') and 'idp-development' not in clusters['clusters']
logs=call('logs','describe_log_groups',logGroupNamePrefix='/aws/eks/idp-development/cluster');assert not logs.get('nextToken') and not logs['logGroups']
assert hashlib.sha256((base/'foundation.tfvars.json').read_bytes()).hexdigest()==oldreview['private_inputs_sha256']
assert hashlib.sha256((base/'foundation.backend.hcl').read_bytes()).hexdigest()==oldreview['backend_sha256']
backend_state=json.loads((base/'terraform-data/foundation/terraform.tfstate').read_text());bootstrap=json.loads((base/'terraform/bootstrap.tfstate').read_text())['outputs']['foundation_backend']['value'];backend=backend_state['backend']
assert backend['type']=='s3'
for key in ['bucket','key','region','encrypt','use_lockfile','allowed_account_ids','workspace_key_prefix']:assert backend['config'][key]==bootstrap[key]
window=base/'foundation-windows'/datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ');window.mkdir(parents=True,mode=0o700)
def save(name,data):
 raw=data if isinstance(data,bytes) else (json.dumps(data,indent=2,default=str)+'\n').encode();fd=os.open(window/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'wb') as h:h.write(raw);h.flush();os.fsync(h.fileno())
env={k:v for k,v in os.environ.items() if k in {'PATH','HOME','TMPDIR','LANG','LC_ALL','SSL_CERT_FILE'}}
env.update(AWS_PROFILE='idp-new',AWS_DEFAULT_REGION='us-east-1',AWS_REGION='us-east-1',AWS_EC2_METADATA_DISABLED='true',TF_DATA_DIR=str(base/'terraform-data/foundation'),TF_WORKSPACE='default',TF_CLI_CONFIG_FILE=str(base/'terraform.rc'),TF_IN_AUTOMATION='true',CHECKPOINT_DISABLE='1')
save('native-preflight.json',{'observed_at':datetime.now(UTC).isoformat(),'identity_matches':True,'public_addresses':ips,'cluster_absent':True,'cluster_log_group_absent':True,'cost_read':str(costpath),'budget_read':str(budgetpath),'old_state_hashes':oldhashes})
planpath=window/'foundation.tfplan'
p=subprocess.run(['terraform','-chdir=infra/foundation','plan','-input=false','-no-color','-lock-timeout=0s','-var-file='+str(base/'foundation.tfvars.json'),'-out='+str(planpath)],cwd=ROOT,env=env,capture_output=True,timeout=180)
save('plan.stdout',p.stdout);save('plan.stderr',p.stderr)
assert p.returncode==0,'Plan stopped; inspect preserved private output'
p=subprocess.run(['terraform','-chdir=infra/foundation','show','-json',str(planpath)],cwd=ROOT,env=env,capture_output=True,timeout=60);save('plan.json',p.stdout);save('show.stderr',p.stderr);assert p.returncode==0
plan=json.loads(p.stdout);changes=[{'address':v['address'],'actions':v['change']['actions']} for v in plan.get('resource_changes',[]) if v['mode']=='managed']
validate_scope(changes);assert len(changes)==50 and all(v['actions']==['create'] for v in changes)
assert plan['variables']['account_id']['value']==context['account_id']
for key,value in inputs.items():assert plan['variables'][key]['value']==value
for p,d in oldreview['source_hashes'].items():assert hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==d
for p,d in oldhashes.items():assert hashlib.sha256(Path(p).read_bytes()).hexdigest()==d
identity()
sha=hashlib.sha256(planpath.read_bytes()).hexdigest()
save('review.json',{'observed_at':datetime.now(UTC).isoformat(),'plan_sha256':sha,'changes':changes,'source_hashes':oldreview['source_hashes'],'account_id':context['account_id'],'region':'us-east-1','cost_estimate_usd_per_day':prices['estimated_total_usd_per_day'],'single_observed_operator_address':True,'backend_verified':True})
assert hashlib.sha256(planpath.read_bytes()).hexdigest()==sha
start=datetime.now(UTC);save('apply-dispatched.json',{'started_at':start.isoformat(),'plan_sha256':sha,'scope':'50 exact initial foundation creates in the verified new account','pid':os.getpid(),'no_service_resources_or_shared_teardown':True})
with open(window/'apply.jsonl','xb',buffering=0) as stdout,open(window/'apply.stderr','xb',buffering=0) as stderr:
 child=subprocess.Popen(['terraform','-chdir=infra/foundation','apply','-json','-input=false',str(planpath)],cwd=ROOT,env=env,stdout=stdout,stderr=stderr)
 save('child-process.json',{'pid':child.pid,'started_at':start.isoformat()})
 print(json.dumps({'status':'apply_started','scope_creates':len(changes),'window':str(window.relative_to(ROOT))}),flush=True)
 last=None
 while child.poll() is None:
  completed=[];active=set()
  for line in (window/'apply.jsonl').read_text(errors='replace').splitlines():
   try:e=json.loads(line)
   except ValueError:continue
   typ=e.get('type');addr=e.get('hook',{}).get('resource',{}).get('addr')
   if typ=='apply_start' and addr:active.add(addr)
   if typ in {'apply_complete','apply_errored'} and addr:active.discard(addr)
   if typ=='apply_complete' and addr:completed.append(addr)
  status={'status':'applying','completed_resources':len(set(completed)),'in_progress':sorted(active),'elapsed_seconds':round((datetime.now(UTC)-start).total_seconds())}
  if status!=last:print(json.dumps(status),flush=True);last=status
  time.sleep(20)
 code=child.returncode
for p,d in oldhashes.items():assert hashlib.sha256(Path(p).read_bytes()).hexdigest()==d
result={'finished_at':datetime.now(UTC).isoformat(),'exit_code':code,'elapsed_seconds':(datetime.now(UTC)-start).total_seconds(),'status':'terraform_returned_success' if code==0 else 'stopped_reconcile_partial_state_no_automatic_retry','old_state_unchanged':True,'plan_sha256':sha}
save('apply-result.json',result);print(json.dumps(result),flush=True)
raise SystemExit(code)
