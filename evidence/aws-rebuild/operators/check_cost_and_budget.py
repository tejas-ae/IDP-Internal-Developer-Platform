"""Read current prices and existing budget alerts, without sending messages."""
import os,json,runpy,hashlib
from pathlib import Path
from datetime import UTC,datetime
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from platform_core.cloud_bootstrap import ROOT
os.umask(0o077)
base=ROOT/'.local/accounts/idp-new';expected=json.loads((base/'context.json').read_text())
s=boto3.Session(profile_name='idp-new',region_name='us-east-1')
def client(service):return s.client(service,config=Config(retries={'total_max_attempts':1},proxies={},connect_timeout=3,read_timeout=8))
c=client('sts')
try:who=c.get_caller_identity()
finally:c.close()
assert who['Account']==expected['account_id'] and who['Arn']==expected['principal_arn']
for key in list(os.environ):
 if key in {'AWS_ACCESS_KEY_ID','AWS_SECRET_ACCESS_KEY','AWS_SESSION_TOKEN','AWS_DEFAULT_PROFILE'}:os.environ.pop(key)
os.environ['AWS_PROFILE']='idp-new'
ns=runpy.run_path(str(ROOT/'scripts/aws_cost_estimate.py'))
with ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(lambda item:ns['quote'](*item),ns['QUOTES']))
fixed=sum(Decimal(r['estimated_usd_per_day']) for r in rows)
prices={'observed_at':datetime.now(UTC).isoformat(),'classification':'Fresh AWS Price List Query estimate, not measured spending or a cap','source_sha256':hashlib.sha256((ROOT/'scripts/aws_cost_estimate.py').read_bytes()).hexdigest(),'rates':rows,'fixed_usd_per_day':str(fixed),'variable_allowance_usd_per_day':'0.60','estimated_total_usd_per_day':str(fixed+Decimal('0.60')),'scope':'Full intended one-node demo including later ALB, one LCU, three IPv4 addresses and 90GiB gp3/30 days. Actual traffic/storage may differ.'}
def save(name,data):
 p=base/(datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')+'-'+name);fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'w') as h:json.dump(data,h,indent=2,default=str)
 return p
save('cost-estimate.json',prices)
b=client('budgets');budgets=[]
try:
 for page in b.get_paginator('describe_budgets').paginate(AccountId=expected['account_id']):
  for budget in page.get('Budgets',[]):
   item={'budget':budget,'notifications':[]}
   for npage in b.get_paginator('describe_notifications_for_budget').paginate(AccountId=expected['account_id'],BudgetName=budget['BudgetName']):
    for notification in npage.get('Notifications',[]):
     subscribers=[]
     for spage in b.get_paginator('describe_subscribers_for_notification').paginate(AccountId=expected['account_id'],BudgetName=budget['BudgetName'],Notification=notification):subscribers.extend(spage.get('Subscribers',[]))
     item['notifications'].append({'notification':notification,'subscribers':subscribers})
   budgets.append(item)
 record={'observed_at':datetime.now(UTC).isoformat(),'status':'read','budgets':budgets}
except ClientError as e:record={'observed_at':datetime.now(UTC).isoformat(),'status':'unavailable','error_code':e.response['Error']['Code']}
finally:b.close()
save('budget-read.json',record)
summary=[]
for v in budgets:
 d=v['budget'];summary.append({'name':d['BudgetName'],'time_unit':d['TimeUnit'],'type':d['BudgetType'],'limit':d.get('BudgetLimit'),'cost_types':d.get('CostTypes'),'filter_expression':d.get('FilterExpression'),'metrics':d.get('Metrics'),'notifications':[{'notification':n['notification'],'subscriber_count':len(n['subscribers'])} for n in v['notifications']]})
print(json.dumps({'estimated_full_demo_usd_per_day':prices['estimated_total_usd_per_day'],'budget_status':record['status'],'budgets':summary,'cloud_writes':0},indent=2,default=str))
