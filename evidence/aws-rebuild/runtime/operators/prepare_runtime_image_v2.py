"""Mirror the retained immutable probe into one fresh owned repository."""
import os,json,subprocess,hashlib,tempfile,shutil,base64,uuid,runpy
from pathlib import Path
from datetime import UTC,datetime,timedelta
import boto3
from botocore.config import Config
from platform_core.cloud_bootstrap import ROOT
from platform_core.writer_mailbox import quiet_http
quiet_http();os.umask(0o077)
base=ROOT/'.local/accounts/idp-new';context=json.loads((base/'context.json').read_text());deployment=json.loads((base/'deployment.json').read_text());assert deployment['foundation_verified']
window=base/'runtime-image-window-2';assert not window.exists(),'Preserve the original attempt for reconciliation';window.mkdir(mode=0o700)
def save(name,data):
 raw=data if isinstance(data,bytes) else (json.dumps(data,indent=2,default=str)+'\n').encode();fd=os.open(window/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'wb') as h:h.write(raw);h.flush();os.fsync(h.fileno())
session=boto3.Session(profile_name='idp-new',region_name='us-east-1')
def call(service,method,**kwargs):
 c=session.client(service,config=Config(retries={'total_max_attempts':1},proxies={},connect_timeout=3,read_timeout=8))
 try:return getattr(c,method)(**kwargs)
 finally:c.close()
who=call('sts','get_caller_identity');assert who['Account']==context['account_id'] and who['Arn']==context['principal_arn']
cluster=call('eks','describe_cluster',name='idp-development')['cluster'];assert cluster['status']=='ACTIVE' and cluster['arn'].split(':')[4]==context['account_id']
module=runpy.run_path(str(ROOT/'scripts/cloud_runtime_check.py'));source=module['IMAGE'];digest=source.split('@',1)[1]
p=subprocess.run(['docker','context','inspect','--format','{{json .Endpoints.docker.Host}}'],capture_output=True,timeout=15);assert p.returncode==0;host=json.loads(p.stdout);assert host.startswith('unix://')
env={k:v for k,v in os.environ.items() if k not in {'DOCKER_CONTEXT','DOCKER_CONFIG'}};env['DOCKER_HOST']=host
p=subprocess.run(['docker','image','inspect',source],env=env,capture_output=True,timeout=20);assert p.returncode==0
image=json.loads(p.stdout)[0];assert image['Architecture']=='amd64' and image['Os']=='linux'
aliases={source,source.removeprefix('docker.io/'),source.removeprefix('docker.io/library/'),source.replace('docker.io/','index.docker.io/',1)}
assert aliases.intersection(image.get('RepoDigests',[]))
assert image.get('Descriptor',{}).get('digest')==digest
fixture=uuid.uuid4().hex[:12];name='idp-check/'+fixture;now=datetime.now(UTC)
source_hashes={'scripts/cloud_runtime_check.py':hashlib.sha256((ROOT/'scripts/cloud_runtime_check.py').read_bytes()).hexdigest(),'controller':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
save('repository-create-dispatched.json',{'started_at':now.isoformat(),'repository_name':name,'fixture':fixture,'account_id':context['account_id'],'source_image':source,'source_hashes':source_hashes})
repo=call('ecr','create_repository',repositoryName=name,imageTagMutability='IMMUTABLE',imageScanningConfiguration={'scanOnPush':False},encryptionConfiguration={'encryptionType':'AES256'},tags=[{'Key':'Project','Value':'idp-check'},{'Key':'Fixture','Value':fixture},{'Key':'ExpiresAt','Value':(now+timedelta(hours=1)).isoformat()}])['repository']
save('repository-create-result.json',repo);assert repo['registryId']==context['account_id'] and repo['repositoryName']==name and repo['imageTagMutability']=='IMMUTABLE'
registry=context['account_id']+'.dkr.ecr.us-east-1.amazonaws.com';assert repo['repositoryUri']==registry+'/'+name
login_dir=Path(tempfile.mkdtemp(prefix='idp-new-ecr-',dir='/private/tmp'));login_dir.chmod(0o700)
try:
 docker=['docker','--config',str(login_dir)]
 auth=call('ecr','get_authorization_token',registryIds=[context['account_id']])['authorizationData'];assert len(auth)==1 and auth[0]['proxyEndpoint']=='https://'+registry
 decoded=base64.b64decode(auth[0]['authorizationToken']);user,password=decoded.split(b':',1);assert user==b'AWS';del decoded,auth
 p=subprocess.run(docker+['login','--username','AWS','--password-stdin',registry],env=env,input=password,capture_output=True,timeout=30);del password
 assert p.returncode==0,'Private registry login failed; token is not logged'
 for f in login_dir.rglob('*'):
  if f.is_file():f.chmod(0o600)
 target=repo['repositoryUri']+':probe'
 p=subprocess.run(docker+['tag',source,target],env=env,capture_output=True,timeout=20);save('tag.stdout',p.stdout);save('tag.stderr',p.stderr);assert p.returncode==0
 save('image-push-dispatched.json',{'started_at':datetime.now(UTC).isoformat(),'repository_arn':repo['repositoryArn'],'target':target,'source_image':source,'source_hashes':source_hashes})
 p=subprocess.run(docker+['push',target],env=env,capture_output=True,timeout=180);save('push.stdout',p.stdout);save('push.stderr',p.stderr);assert p.returncode==0,'Push stopped; preserve the original attempt and reconcile read-only'
finally:shutil.rmtree(login_dir)
detail=call('ecr','describe_images',registryId=context['account_id'],repositoryName=name,imageIds=[{'imageTag':'probe'}])['imageDetails'];assert len(detail)==1 and detail[0]['imageDigest']==digest
native=call('ecr','batch_get_image',registryId=context['account_id'],repositoryName=name,imageIds=[{'imageDigest':digest}]);assert not native.get('failures') and len(native['images'])==1
manifest=native['images'][0]['imageManifest'];assert 'sha256:'+hashlib.sha256(manifest.encode()).hexdigest()==digest
save('native-image.json',{'image_details':detail,'image_manifest':manifest})
record={'observed_at':datetime.now(UTC).isoformat(),'fixture_id':fixture,'repository_name':name,'repository_arn':repo['repositoryArn'],'repository_uri':repo['repositoryUri'],'source_image':source,'image_digest':digest,'image_reference':repo['repositoryUri']+'@'+digest,'source_hashes':source_hashes,'source_architecture':'amd64','source_os':'linux','image_pushed':True,'registry_manifest_matches_source':True,'temporary_login_files_removed':not login_dir.exists(),'repository_removed':False}
save('image.json',record)
print(json.dumps({'status':'runtime_image_verified','manifest_matches_source':True,'architecture':'amd64','temporary_login_files_removed':True,'repository_retained_for_runtime_check':True,'private_record':str((window/'image.json').relative_to(ROOT))}),flush=True)
