"""Read only the explicitly selected new account; never use historical state."""
import os,json,hashlib,re
from pathlib import Path
from datetime import UTC,datetime
from concurrent.futures import ThreadPoolExecutor
import boto3,botocore.session,certifi
from botocore.config import Config
from botocore.exceptions import ClientError
from platform_core.cloud_bootstrap import ROOT
from platform_core.writer_mailbox import quiet_http
quiet_http()
PROFILE='idp-new'; REGION='us-east-1'
old_path=ROOT/'.local/cloud/context.json';old_raw=old_path.read_bytes();old=json.loads(old_raw)
configured=boto3.Session(profile_name=PROFILE,region_name=REGION)
credentials=configured.get_credentials()
assert credentials is not None and credentials.method=='shared-credentials-file','Unexpected credential source'
f=credentials.get_frozen_credentials()
assert not f.token,'Expected the owner-configured non-root IAM user profile'
assert not os.environ.get('AWS_ACCESS_KEY_ID') and not os.environ.get('AWS_SECRET_ACCESS_KEY') and not os.environ.get('SSLKEYLOGFILE')
credential_path=Path.home()/'.aws/credentials';credential_hash=hashlib.sha256(credential_path.read_bytes()).hexdigest()
def unchanged():
 assert old_path.read_bytes()==old_raw,'Historical context changed'
 assert hashlib.sha256(credential_path.read_bytes()).hexdigest()==credential_hash,'Credentials changed during read'
def client(service):
 unchanged()
 session=botocore.session.Session()
 session.get_component('config_store').set_config_variable('profile',None)
 session.set_config_variable('config_file',os.devnull);session.set_config_variable('credentials_file',os.devnull)
 return boto3.Session(botocore_session=session,aws_access_key_id=f.access_key,aws_secret_access_key=f.secret_key).client(service,region_name=REGION,verify=certifi.where(),config=Config(proxies={},retries={'total_max_attempts':1},connect_timeout=3,read_timeout=8))
def read(service,method,key=None,**kwargs):
 try:
  c=client(service)
  try:
   if c.can_paginate(method):
    assert key is not None
    data=[]
    for page in c.get_paginator(method).paginate(**kwargs):data.extend(page.get(key,[]))
   else:
    data=getattr(c,method)(**kwargs)
    if key is not None:data=data.get(key,[])
  finally:c.close()
  unchanged()
  return {'status':'read','data':data}
 except ClientError as e:return {'status':'unavailable','error_code':e.response['Error']['Code']}
 except Exception as e:return {'status':'unavailable','error_type':type(e).__name__}
identity=read('sts','get_caller_identity')
if identity['status']!='read':
 print(json.dumps({'identity':{k:v for k,v in identity.items() if k!='data'},'cloud_writes':0}));raise SystemExit(2)
who=identity['data'];account=who['Account']
assert re.fullmatch(r'[0-9]{12}',account) and account!=old['account_id'],'New account must differ from historical account'
assert re.fullmatch(r'arn:aws:iam::'+account+r':user/[A-Za-z0-9+=,.@_/-]+',who['Arn']),'Expected a non-root IAM user'
queries=[('ec2','describe_instances','Reservations',{}),('ec2','describe_volumes','Volumes',{}),('ec2','describe_nat_gateways','NatGateways',{}),('ec2','describe_addresses','Addresses',{}),('ec2','describe_vpcs','Vpcs',{}),('ec2','describe_vpc_endpoints','VpcEndpoints',{}),('ec2','describe_availability_zones','AvailabilityZones',{}),('eks','list_clusters','clusters',{}),('elbv2','describe_load_balancers','LoadBalancers',{}),('rds','describe_db_instances','DBInstances',{}),('ecr','describe_repositories','repositories',{}),('s3','list_buckets','Buckets',{}),('logs','describe_log_groups','logGroups',{}),('iam','list_roles','Roles',{}),('iam','list_open_id_connect_providers','OpenIDConnectProviderList',{}),('freetier','get_account_plan_state',None,{}),('billing','get_credits','credits',{'accountId':account,'startDate':datetime(2026,1,1,tzinfo=UTC),'endDate':datetime.now(UTC),'payerAccountFlag':False})]
def execute(q):
 service,method,key,kwargs=q
 return service+'.'+method,read(service,method,key,**kwargs)
with ThreadPoolExecutor(max_workers=5) as pool:results=dict(pool.map(execute,queries))
unchanged()
now=datetime.now(UTC)
out=ROOT/'.local/ci/account-migration'/now.strftime('%Y%m%dT%H%M%SZ')
out.mkdir(mode=0o700)
report={'observed_at':now.isoformat(),'profile':PROFILE,'region':REGION,'identity':who,'different_from_historical_account':True,'non_root_iam_user':True,'results':results,'scope':'Read-only regional inventory plus global IAM/S3 and account billing metadata. No other region scan.','cloud_writes':0,'historical_context_changed':False}
p=out/'new-account-readiness.json';fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as h:json.dump(report,h,indent=2,default=str)
summary={}
for key,r in results.items():
 if r['status']!='read':summary[key]=r;continue
 rows=r['data']
 if key=='ec2.describe_instances':summary[key]={'instances':[{'type':v['InstanceType'],'state':v['State']['Name']} for group in rows for v in group.get('Instances',[])]}
 elif key=='ec2.describe_vpcs':summary[key]={'count':len(rows),'default_count':sum(bool(v.get('IsDefault')) for v in rows),'cidrs':[v.get('CidrBlock') for v in rows]}
 elif key=='ec2.describe_availability_zones':summary[key]={'available_zone_ids':[v['ZoneId'] for v in rows if v.get('State')=='available']}
 elif key=='freetier.get_account_plan_state':summary[key]={k:v for k,v in rows.items() if k not in {'accountId','ResponseMetadata'}}
 elif key=='billing.get_credits':summary[key]=[{'status':v.get('creditStatus'),'initial':v.get('initialAmount'),'remaining':v.get('remainingAmount'),'estimated':v.get('estimatedAmount'),'starts':v.get('startDate'),'expires':v.get('endDate'),'products':v.get('applicableProductNames')} for v in rows]
 else:summary[key]={'count':len(rows)}
print(json.dumps({'observed_at':now.isoformat(),'profile':PROFILE,'region':REGION,'different_account_verified':True,'non_root_verified':True,'summary':summary,'cloud_writes':0,'private_report':str(p.relative_to(ROOT))},default=str,indent=2))
