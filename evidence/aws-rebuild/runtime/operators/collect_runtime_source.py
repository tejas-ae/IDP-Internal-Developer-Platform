"""Retain and verify the exact hosted source run before runtime fixture execution."""
import os,json,subprocess,hashlib,tarfile,io,zipfile
from pathlib import Path,PurePosixPath
from datetime import UTC,datetime
from xml.etree import ElementTree as ET
from platform_core.cloud_bootstrap import ROOT
os.umask(0o077)
folder=ROOT/'.local/accounts/idp-new/runtime-source';assert not folder.exists();folder.mkdir(mode=0o700)
repo='tejas-ae/IDP-Internal-Developer-Platform';source='7e4f04048510a1b1c0cbf2cd55d7f55065385cf5';run='41353803268'
def save(name,data):
 raw=data if isinstance(data,bytes) else (json.dumps(data,indent=2,default=str)+'\n').encode();fd=os.open(folder/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'wb') as h:h.write(raw)
def gh(args):
 p=subprocess.run(['gh',*args],cwd=ROOT,capture_output=True,timeout=60);assert p.returncode==0,'Read-only GitHub request failed';return p.stdout
print(json.dumps({'status':'waiting_for_source_verification','run_id':int(run)}),flush=True)
with open(folder/'watch.log','xb') as log:
 p=subprocess.run(['gh','run','watch',run,'--repo',repo,'--interval','20','--exit-status'],cwd=ROOT,stdout=log,stderr=log,timeout=1200)
assert p.returncode==0,'Source run did not pass; preserve failed metadata and do not start runtime fixture'
raw=gh(['run','view',run,'--repo',repo,'--json','databaseId,headSha,status,conclusion,event,number,url,jobs']);save('run.json',raw);metadata=json.loads(raw)
assert metadata['databaseId']==int(run) and metadata['headSha']==source and metadata['event']=='push' and metadata['status']=='completed' and metadata['conclusion']=='success'
jobs=[j for j in metadata['jobs'] if j['name']=='Tests and container'];assert len(jobs)==1 and jobs[0]['conclusion']=='success' and all(s['conclusion']=='success' for s in jobs[0]['steps'])
identity=[j for j in metadata['jobs'] if j['name']=='Verify publishing identity'];assert len(identity)==1 and identity[0]['conclusion']=='skipped'
a=gh(['api','--method','GET','repos/'+repo+'/actions/runs/'+run+'/artifacts']);save('artifacts.json',a);artifacts=json.loads(a)
assert artifacts['total_count']==len(artifacts['artifacts'])==1;artifact=artifacts['artifacts'][0]
assert artifact['name']==f'verification-{run}-1' and not artifact['expired']
link=artifact['workflow_run'];assert link['id']==int(run) and link['head_sha']==source and link['head_branch']=='main' and link['repository_id']==link['head_repository_id']==1417915690
raw=gh(['api','--method','GET','repos/'+repo+'/actions/artifacts/'+str(artifact['id'])+'/zip']);assert len(raw)<25000000 and artifact['digest']=='sha256:'+hashlib.sha256(raw).hexdigest();save('reports.zip',raw)
names={'tests.xml','terraform-check.json','image-check.json','holder-image-check.json'};reports={}
with zipfile.ZipFile(io.BytesIO(raw)) as z:
 assert len(z.infolist())==4
 for f in z.infolist():
  path=PurePosixPath(f.filename);assert not path.is_absolute() and '..' not in path.parts and not f.is_dir() and path.name in names and path.name not in reports and f.file_size<10000000
  reports[path.name]=z.read(f)
assert set(reports)==names
for n,v in reports.items():save(n,v)
paths=['src','scripts','tests','migrations','templates','infra','deploy','.github','Makefile','pyproject.toml','uv.lock','.python-version','.env.example','.gitignore']
raw=subprocess.check_output(['git','archive','--format=tar.gz',source,'--',*paths],cwd=ROOT);save('source.tar.gz',raw);inputs={};blobs={}
for record in subprocess.check_output(['git','ls-tree','-r','-z','--format=%(objecttype)%x09%(objectname)%x09%(path)',source,'--',*paths],cwd=ROOT).split(b'\0'):
 if record:
  kind,oid,name=record.decode().split('\t',2);assert kind=='blob';blobs[name]=oid
with tarfile.open(fileobj=io.BytesIO(raw)) as t:
 for member in t:
  if member.isdir():continue
  assert member.isfile();path=PurePosixPath(member.name);assert not path.is_absolute() and '..' not in path.parts and member.name not in inputs
  data=t.extractfile(member).read();assert hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()==blobs[member.name]
  inputs[member.name]=hashlib.sha256(data).hexdigest()
assert set(inputs)==set(blobs);save('input-hashes.json',inputs)
xml=ET.fromstring(reports['tests.xml']);suites=xml.findall('testsuite') if xml.tag=='testsuites' else [xml]
counts={k:sum(int(s.get(k,0)) for s in suites) for k in ['tests','failures','errors','skipped']};assert counts=={'tests':3892,'failures':0,'errors':0,'skipped':0}
cases=list(xml.iter('testcase'));assert len(cases)==counts['tests'];selected=[c for c in cases if c.get('classname','').split('.')[-1]=='test_cloud_runtime_manifests'];assert len(selected)==6 and all(not any(c.find(k) is not None for k in ['failure','error','skipped']) for c in selected)
parsed={n:json.loads(reports[n]) for n in names-{'tests.xml'}}
for name,report in parsed.items():
 assert report['source_commit']==source and report['success'] and report['aws_resources_created']==0
 for name,digest in report['input_checksums'].items():assert inputs[name]==digest
terraform=parsed['terraform-check.json'];assert sum(v['passed'] for v in terraform['results'])==49 and sum(v['failed'] for v in terraform['results'])==0
for name,count in [('image-check.json',6),('holder-image-check.json',22)]:
 report=parsed[name];assert len(report['checks'])==count and all(v is True for v in report['checks'].values()) and report['registry_upload_performed'] is False
critical={p:inputs[p] for p in ['scripts/cloud_runtime_check.py','tests/test_cloud_runtime_manifests.py']}
for p,digest in critical.items():assert hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==digest
receipt={'observed_at':datetime.now(UTC).isoformat(),'classification':'Exact-source hosted verification; no live AWS deployment','source_commit':source,'run_id':int(run),'run_url':metadata['url'],'artifact_digest':artifact['digest'],'source_archive_sha256':hashlib.sha256(raw).hexdigest(),'source_input_count':len(inputs),'critical_source_hashes':critical,'python_counts':counts,'new_probe_cases_included':6,'terraform_mock_passed':49,'application_container_checks':6,'holder_container_checks':22,'publishing_identity_job':'skipped','aws_resources_created':0,'success':True}
save('verification.json',receipt);print(json.dumps(receipt,indent=2),flush=True)
