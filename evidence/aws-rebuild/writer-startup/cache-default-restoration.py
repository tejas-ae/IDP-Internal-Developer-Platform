
import hashlib,json,os,shutil,subprocess,sys,time
from copy import deepcopy
from datetime import UTC,datetime
from pathlib import Path
from botocore.validate import validate_parameters
from platform_core.cloud_bootstrap import write_private
from platform_core.deletion_inventory import checksum
from platform_core.writer_connections import OriginalAwsReads,RetainedAwsIdentity
from platform_core.writer_operator import RetainedWriterSelection,_private_json
if sys.flags.optimize:raise RuntimeError('Optimized Python is not permitted')
b=Path(os.environ['IDP_WRITER_LEDGER']);out=b/'observed-cache-default-restoration';operation=sys.argv[1]
cache=b/'writer-observed-recovery-cache';window=b/'writer-observed-recovery-window'
review,review_hash=_private_json(cache/'review.json');scope=review['scope'];assert checksum(scope)==review['scope_sha256']
assert scope['cluster']=='idp-development' and scope['region']=='us-east-1' and scope['restore']['configurationValues']=='{}'
assert hashlib.sha256((cache/'cache-window.py').read_bytes()).hexdigest()==review['controller_sha256']
old,old_hash=_private_json(cache/'execution.json');state,state_hash=_private_json(window/'window-execution.json')
assert state['state']=='cache_restoration_requires_review' and state['stage']=='apply_cache'
assert old['scope_sha256']==review['scope_sha256'] and old['stages']['apply']['send_claimed'] is True and 'result' not in old['stages']['apply'] and 'restore' not in old['stages']
audit,audit_hash=_private_json(b/'observed-cache-stop-readback/result.json');lookup,lookup_hash=_private_json(b/'observed-cache-update-readback-2/result.json')
assert audit['native_readback_succeeded'] and audit['cache_generation']==18 and audit['cache_ready'] and audit['helper_process_started'] is False and not any(audit['service_only_deny_policies_present'].values())
assert lookup['success'] and lookup['single_update_in_original_request_interval'] and lookup['configuration_matches_original_request']
identity=RetainedAwsIdentity(RetainedWriterSelection(Path(os.environ['IDP_RETAINED_RUNTIME']),preparation='initial'));reads=OriginalAwsReads(identity,services=('sts','eks'))
try:
 caller=reads._call('sts','get_caller_identity');assert caller['Account']==identity.context['account_id'] and caller['Arn']==identity.context['principal_arn']
 client=reads.clients['eks'];assert client.meta.config.retries['total_max_attempts']==1
 validate_parameters(scope['restore'],client.meta.service_model.operation_model('UpdateAddon').input_shape)
 previous=client.describe_update(name=scope['cluster'],addonName='eks-pod-identity-agent',updateId=lookup['matched_update_id'])['update']
 assert previous['status']=='Successful' and not previous.get('errors')
 assert json.loads({p['type']:p['value'] for p in previous['params']}['ConfigurationValues'])==json.loads(scope['apply']['configurationValues'])
 installed=_private_json(b/'writer-connection-preparation-4/attachment-inputs.json')[0];aws=Path(shutil.which('aws')).resolve();kubectl=Path(shutil.which('kubectl')).resolve();kube=Path(installed['attach_kubeconfig'])
 for p,k in [(aws,'aws_binary_sha256'),(kubectl,'kubectl_binary_sha256'),(kube,'kubeconfig_sha256')]:assert hashlib.sha256(p.read_bytes()).hexdigest()==installed[k]
 frozen=identity._credentials.get_frozen_credentials();env={'PATH':str(aws.parent)+':/usr/bin:/bin','AWS_ACCESS_KEY_ID':frozen.access_key,'AWS_SECRET_ACCESS_KEY':frozen.secret_key,'AWS_CONFIG_FILE':'/dev/null','AWS_SHARED_CREDENTIALS_FILE':'/dev/null','AWS_EC2_METADATA_DISABLED':'true','AWS_REGION':'us-east-1','AWS_DEFAULT_REGION':'us-east-1','AWS_STS_REGIONAL_ENDPOINTS':'regional','AWS_ENDPOINT_URL_STS':'https://sts.us-east-1.amazonaws.com','AWS_MAX_ATTEMPTS':'1','AWS_CLI_AUTO_PROMPT':'off','AWS_PAGER':''}
 def observe():
  identity.current();addon=client.describe_addon(clusterName=scope['cluster'],addonName='eks-pod-identity-agent')['addon']
  assert addon['addonArn']==scope['addon_arn'] and addon['addonVersion']==scope['addon_version'] and addon['status']=='ACTIVE' and not addon.get('health',{}).get('issues')
  p=subprocess.run([str(kubectl),'--kubeconfig',str(kube),'--context','idp-aws','--cache-dir',str(out/'kubectl-cache'),'--request-timeout=8s','get','daemonset','eks-pod-identity-agent','-n','kube-system','-o','json'],env=env,capture_output=True,timeout=15,close_fds=True)
  assert p.returncode==0 and len(p.stdout)<=1048576
  ds=json.loads(p.stdout);assert ds['metadata']['uid']==scope['daemonset_uid'] and ds['metadata']['generation']==ds['status']['observedGeneration']
  assert all(ds['status'].get(k)==1 for k in ['desiredNumberScheduled','updatedNumberScheduled','numberReady','numberAvailable'])
  normalized=deepcopy(ds['spec']);args=normalized['template']['spec']['containers'][0]['args'];normalized['template']['spec']['containers'][0]['args']=scope['original_daemonset_spec']['template']['spec']['containers'][0]['args'];assert normalized==scope['original_daemonset_spec'];identity.current();return addon,ds,args
 addon,ds,args=observe();assert json.loads(addon.get('configurationValues') or '{}')==json.loads(scope['apply']['configurationValues']) and ds['metadata']['generation']==audit['cache_generation']
 expected=scope['original_daemonset_spec']['template']['spec']['containers'][0]['args']
 assert args==expected+['--max-cache-size','0']
 selected={'cache_scope_sha256':review['scope_sha256'],'request':scope['restore'],'old_execution_sha256':old_hash,'old_window_sha256':state_hash,'native_audit_sha256':audit_hash,'update_lookup_sha256':lookup_hash,'matching_apply_update_id':lookup['matched_update_id'],'native_generation':ds['metadata']['generation'],'native_spec_sha256':checksum(ds['spec']),'restoration_controller_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'maximum_updates':1,'writer_retry':False,'permission_grants':0,'resource_deletions':0,'shared_teardown':False}
 if operation=='prepare':
  assert not (out/'proposal.json').exists();write_private(out/'proposal.json',{'scope':selected,'scope_sha256':checksum(selected),'prepared_at':datetime.now(UTC).isoformat(),'approved':False});print('Restoration-only proposal prepared after fresh native reads. No cloud writes.');sys.exit(0)
 proposal=_private_json(out/'proposal.json')[0];approval=_private_json(out/'approval.json')[0];assert selected==proposal['scope'] and approval=={'scope_sha256':proposal['scope_sha256'],'explicit_owner_approval':True,'owner_answer':'Approve restoration only'}
 claim={'scope_sha256':proposal['scope_sha256'],'request_sha256':checksum(scope['restore']),'claimed_at':datetime.now(UTC).isoformat(),'send_claimed':True,'automatic_retry':False}
 fd=os.open(out/'execution.json',os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 with os.fdopen(fd,'w') as f:json.dump(claim,f);f.flush();os.fsync(f.fileno())
 fd=os.open(out,os.O_RDONLY|os.O_DIRECTORY)
 try:os.fsync(fd)
 finally:os.close(fd)
 identity.current();reply=client.update_addon(**scope['restore'])['update'];write_private(out/'returned-update.json',json.loads(json.dumps(reply,default=str)))
 deadline=time.monotonic()+600
 while True:
  identity.current();update=client.describe_update(name=scope['cluster'],addonName='eks-pod-identity-agent',updateId=reply['id'])['update']
  if update['status']=='Successful':break
  assert update['status']=='InProgress' and time.monotonic()<deadline;time.sleep(5)
 addon,ds,args=observe();assert json.loads(addon.get('configurationValues') or '{}')=={} and args==expected and ds['spec']==scope['original_daemonset_spec'] and ds['metadata']['generation']==selected['native_generation']+1
 assert _private_json(cache/'execution.json')[1]==old_hash and _private_json(window/'window-execution.json')[1]==state_hash
 write_private(out/'result.json',{'observed_at':datetime.now(UTC).isoformat(),'scope_sha256':proposal['scope_sha256'],'result':'verified','default_configuration':True,'addon_active_ready':True,'generation':ds['metadata']['generation'],'original_uncertain_response_preserved':True,'original_failed_window_preserved':True,'update_attempts':1,'writer_retry':False,'permission_grants':0,'resource_deletions':0,'shared_teardown':False});print('Default cache restored and independently observed Active/Ready; writer window remains stopped.')
finally:reads.close()
