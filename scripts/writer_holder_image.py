"""Build the holder dependency closure and check it in isolated local containers."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from platform_core.cloud_bootstrap import ROOT
from platform_core.cloud_foundation import committed
from platform_core.deletion_inventory import require
from platform_core.holder_image import COMMAND, LABEL, checksums, dependency_paths, owned_container, stage
from platform_core.runner_contract import Rejected

PROBE = r"""
import hashlib,importlib,json,os,pathlib,subprocess,uuid
from datetime import UTC,datetime,timedelta
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
root=pathlib.Path('/opt/idp')
build=json.loads((root/'build.json').read_bytes())
expected=build['runtime_files']
actual={str(p.relative_to(root)) for d in ['src','scripts','deploy'] for p in (root/d).rglob('*') if p.is_file()}
checks={
 'exact_runtime_file_set':actual==set(expected),
 'runtime_bytes_match_manifest':all(hashlib.sha256((root/p).read_bytes()).hexdigest()==h for p,h in expected.items()),
 'requirements_match_manifest':hashlib.sha256((root/'requirements.txt').read_bytes()).hexdigest()==build['requirements_sha256'],
 'actual_nonroot_process':os.getuid()==os.getgid()==10000,
 'application_not_writable':not os.access(root,os.W_OK),
 'no_operator_state_in_runtime':not (root/'.local').exists(),
 'no_inherited_cloud_or_job_tokens':all(not os.environ.get(k) for k in ['AWS_ACCESS_KEY_ID','AWS_SECRET_ACCESS_KEY','AWS_SESSION_TOKEN','AWS_PROFILE','AWS_ROLE_ARN','AWS_WEB_IDENTITY_TOKEN_FILE','AWS_CONTAINER_CREDENTIALS_FULL_URI','ACTIONS_ID_TOKEN_REQUEST_TOKEN','GITHUB_TOKEN','GH_TOKEN']),
 'explicit_null_cloud_files':os.environ.get('AWS_CONFIG_FILE')==os.environ.get('AWS_SHARED_CREDENTIALS_FILE')=='/dev/null',
}
for module in build['modules']:importlib.import_module(module)
checks['complete_source_closure_imports']=True
checks['installed_dependencies_consistent']=subprocess.run(['/opt/idp/.venv/bin/pip','check'],capture_output=True).returncode==0
directory=pathlib.Path('/tmp/holder-image-fixture');directory.mkdir(mode=0o700)
key=ec.generate_private_key(ec.SECP256R1());now=datetime.now(UTC)
name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Offline holder image fixture')])
ca=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(hours=1)).add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True).sign(key,hashes.SHA256())
ca_path=directory/'ca.pem';ca_path.write_bytes(ca.public_bytes(serialization.Encoding.PEM));ca_path.chmod(0o600)
sid=str(uuid.uuid4())
binding={'service_id':sid,'operation_id':str(uuid.uuid4()),'generation':3,'plan_sha256':'a'*64,'action_id':str(uuid.uuid4()),'step':'writers_fenced','workflow_id':'offline-image-fixture','run_id':str(uuid.uuid4()),'namespace':'offline-image-fixture','evidence_mode':'aws'}
def profile(kind):
 prefix='idp-run-' if kind=='runner' else 'idp-publish-'
 role=prefix+sid.replace('-','')
 context={'issuer':'https://oidc.eks.us-east-1.amazonaws.com/id/'+'A'*32,'namespace':role,'service_account_uid':str(uuid.uuid4()),'pod_name':'offline-fixture','pod_uid':str(uuid.uuid4())} if kind=='runner' else {'source':build['source_commit'],'run_id':'1','attempt':'1'}
 return {'schema':1,'binding':binding,'holder_selection_sha256':'b'*64,'kind':kind,'account':'111122223333','role':{'name':role,'arn':'arn:aws:iam::111122223333:role/'+role,'id':'AROA'+'A'*17},'context':context,'check_run_id':None if kind=='runner' else '1','endpoint':{'address':'127.0.0.1','port':15443,'server_name':'holder.test','certificate_sha256':'d'*64},'lifetime_seconds':60}
def invoke(value,mode=0o600):
 path=directory/'profile.json';path.write_bytes(json.dumps(value,sort_keys=True,separators=(',',':')).encode());path.chmod(mode)
 return subprocess.run(['/opt/idp/.venv/bin/python','/opt/idp/scripts/writer_holder.py','--profile',str(path),'--ca',str(ca_path),'--stdio','--check'],capture_output=True,text=True,timeout=15)
for kind in ['runner','publisher']:
 reply=invoke(profile(kind))
 checks[kind+'_profile_validation_without_external_calls']=reply.returncode==0 and reply.stdout=='' and json.loads(reply.stderr)=={'configuration_validated':True,'external_calls':False}
bad=profile('runner');bad['role']['arn']='arn:aws:iam::999988887777:role/unrelated'
checks['foreign_role_profile_refused']=invoke(bad).returncode==1
checks['public_profile_permissions_refused']=invoke(profile('runner'),0o644).returncode==1
print(json.dumps({'source_commit':build['source_commit'],'checks':checks,'runtime_file_count':len(expected),'module_count':len(build['modules']),'simulated_structural_profiles_only':True,'success':all(checks.values())}))
"""


def selected_files():
    candidates = subprocess.check_output(
        ["git", "ls-files", "src", "scripts"], cwd=ROOT, text=True
    ).splitlines()
    runtime = dependency_paths(ROOT, candidates)
    inputs = sorted(
        set(runtime)
        | {
            "deploy/writer-holder/Dockerfile",
            "src/platform_core/holder_image.py",
            "src/platform_core/writer_attach.py",
            "src/platform_core/cloud_bootstrap.py",
            "src/platform_core/cloud_foundation.py",
            "scripts/writer_holder_image.py",
            "tests/test_holder_image.py",
            "pyproject.toml",
            "uv.lock",
            ".github/workflows/verify.yml",
        }
    )
    return runtime, inputs


def _modules(runtime):
    names = []
    for name in runtime:
        path = Path(name)
        if path.suffix != ".py":
            continue
        parts = list(path.with_suffix("").parts)
        if parts[0] == "src":
            parts = parts[1:]
            if parts[-1] == "__init__":
                parts = parts[:-1]
            names.append(".".join(parts))
        else:
            names.append(path.stem)
    return sorted(names)


def check(output):
    output = Path(output).resolve()
    require(
        output.is_relative_to(ROOT / ".local/ci") and not output.exists(),
        "holder_image_preserve_existing_report",
    )
    runtime, inputs = selected_files()
    snapshot = checksums(ROOT, inputs)
    source = committed(snapshot)
    fixture = uuid4().hex
    directory = ROOT / ".local/ci/holder-image-runs" / fixture
    directory.mkdir(parents=True, mode=0o700)
    context = directory / "context"
    context.mkdir(mode=0o700)
    tag = "idp-writer-holder-check:" + source[:12] + "-" + fixture[:12]
    report = {
        "classification": "Actual local Linux holder-image build and isolated offline checks; API/cloud responses and profile identities unverified",
        "source_commit": source,
        "input_checksums": snapshot,
        "fixture_id": fixture,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "success": False,
        "aws_resources_created": 0,
        "registry_upload_performed": False,
        "holders_installed": 0,
        "runtime_ready": False,
        "shared_teardown": False,
    }
    planned = []
    image = None

    def run(args, name, timeout=180, allowed=(0,)):
        result = subprocess.run(
            args, cwd=ROOT, capture_output=True, text=True, timeout=timeout, close_fds=True
        )
        path = directory / (name + ".log")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as log:
            log.write(result.stdout + result.stderr)
        require(result.returncode in allowed, "holder_image_step_failed_" + name)
        return result.stdout.strip()

    def retained(name):
        ids = run(["docker", "ps", "-q", "--no-trunc"], name + "-ids").splitlines()
        if not ids:
            return {}
        template = "{{json .Id}} {{json .Image}} {{json .State.StartedAt}} {{json .State.Running}}"
        rows = run(["docker", "inspect", "--format", template, *ids], name + "-states").splitlines()
        return dict(zip(ids, rows, strict=True))

    before = retained("retained-before")
    selectors = [ROOT / ".local/cloud" / (p + "-worker-image.json") for p in ("cloud", "release", "delete")]
    selection_hashes = {
        p: hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None for p in selectors
    }
    try:
        requirements = run(["uv", "export", "--frozen", "--no-dev", "--no-emit-project"], "requirements")
        requirements = (
            "\n".join(line for line in requirements.splitlines() if not line.startswith("#")) + "\n"
        )
        stage(ROOT, context, runtime, snapshot)
        (context / "requirements.txt").write_text(requirements)
        shutil.copyfile(ROOT / "deploy/writer-holder/Dockerfile", context / "Dockerfile")
        manifest = {
            "schema": 1,
            "source_commit": source,
            "input_checksums": snapshot,
            "runtime_files": {n: snapshot[n] for n in runtime},
            "modules": _modules(runtime),
            "requirements_sha256": hashlib.sha256(requirements.encode()).hexdigest(),
        }
        (context / "build.json").write_text(json.dumps(manifest, sort_keys=True) + "\n")
        for path in context.rglob("*"):
            path.chmod(0o755 if path.is_dir() else 0o644)
        started = time.monotonic()
        run(
            [
                "docker",
                "build",
                "--platform",
                "linux/amd64",
                "--provenance=false",
                "--sbom=false",
                "--label",
                LABEL + "=" + fixture,
                "--label",
                "org.opencontainers.image.revision=" + source,
                "-t",
                tag,
                str(context),
            ],
            "build",
            timeout=480,
        )
        report["build_seconds"] = time.monotonic() - started
        built = json.loads(run(["docker", "image", "inspect", tag], "image-inspect"))[0]
        image = built["Id"]
        report.update(
            image_id=image,
            local_tag=tag,
            requirements_sha256=manifest["requirements_sha256"],
            runtime_file_count=len(runtime),
            module_count=len(manifest["modules"]),
        )
        report["checks"].update(
            linux_amd64_image=built["Os"] == "linux" and built["Architecture"] == "amd64",
            nonroot_image_user=built["Config"]["User"] == "10000:10000",
            expected_entrypoint=built["Config"]["Entrypoint"] == COMMAND,
        )
        for purpose in ("help", "offline"):
            name = "idp-holder-check-" + fixture[:20] + "-" + purpose
            planned.append({"name": name, "id": None})
            (directory / "journal.json").write_text(
                json.dumps({"fixture": fixture, "image_id": image, "containers": planned}) + "\n"
            )
            args = [
                "docker",
                "create",
                "--name",
                name,
                "--label",
                LABEL + "=" + fixture,
                "--network",
                "none",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--pids-limit=64",
                "--memory=512m",
                "--cpus=1",
                "--tmpfs",
                "/tmp:rw,size=32m,uid=10000,gid=10000",
            ]
            if purpose == "offline":
                args += ["--entrypoint", COMMAND[0], image, "-c", PROBE]
            else:
                args += [image, "--help"]
            container_id = run(args, purpose + "-create")
            planned[-1]["id"] = container_id
            observed = json.loads(run(["docker", "inspect", container_id], purpose + "-inspect"))[0]
            owned_container(observed, fixture, name, image, container_id)
            host = observed["HostConfig"]
            require(
                host["CapDrop"] == ["ALL"] and "no-new-privileges" in host["SecurityOpt"],
                "holder_image_restricted_runtime",
            )
            raw = run(["docker", "start", "-a", container_id], purpose + "-run", timeout=90)
            completed = json.loads(run(["docker", "inspect", container_id], purpose + "-exit"))[0]
            require(
                completed["State"]["ExitCode"] == 0 and not completed["State"]["Running"],
                "holder_image_probe_failed",
            )
            if purpose == "help":
                report["checks"]["actual_default_entrypoint_help"] = (
                    "--stdio" in raw and "--profile" in raw and "--check" in raw
                )
            else:
                reply = json.loads(raw)
                require(
                    reply["source_commit"] == source and reply["success"] is True,
                    "holder_image_offline_probe_failed",
                )
                report["checks"].update(reply["checks"])
                report["checks"]["restricted_offline_runtime"] = True
                report["simulated_structural_profiles_only"] = reply["simulated_structural_profiles_only"]
        require(checksums(ROOT, inputs) == snapshot, "holder_image_source_changed_after_build")
    except Exception as error:
        report["failure_type"] = type(error).__name__
        # Both only carry fixed names of steps, never output of a program.
        if isinstance(error, (RuntimeError, Rejected)):
            report["failure_step"] = str(error)
    finally:
        try:
            for entry in planned:
                raw = run(
                    ["docker", "inspect", entry["name"]], entry["name"] + "-cleanup-inspect", allowed=(0, 1)
                )
                if not raw:
                    continue
                observed = json.loads(raw)[0]
                owned_container(observed, fixture, entry["name"], image, entry["id"])
                run(["docker", "rm", "-f", observed["Id"]], entry["name"] + "-remove")
            remaining = run(
                ["docker", "ps", "-aq", "--filter", "label=" + LABEL + "=" + fixture], "owned-absence"
            )
            report["checks"]["owned_containers_removed"] = not remaining
            after = retained("retained-after")
            report["checks"]["retained_running_containers_unchanged"] = all(
                after.get(k) == v for k, v in before.items()
            )
            report["checks"]["retained_image_selections_unchanged"] = all(
                (hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None) == h
                for p, h in selection_hashes.items()
            )
        except Exception as error:
            report["cleanup_failure_type"] = type(error).__name__
        report["finished_at"] = datetime.now(UTC).isoformat()
        report["success"] = (
            bool(report["checks"])
            and all(report["checks"].values())
            and "failure_type" not in report
            and "cleanup_failure_type" not in report
        )
        report["limits"] = [
            "Profiles/actions and CA in the offline probe are isolated structural fixtures, never original catalog identities or live readiness proof.",
            "Network-disabled containers validate imports, layout and check-only behavior; no real AWS, issuer, holder TLS, projected token or Kubernetes attachment runs.",
            "The local image ID is a Docker configuration digest, not a published registry manifest digest; the local cache is retained.",
            "Only exact newly owned isolated probe containers are removed. Retained containers, selected worker images, canonical catalogs and journals are not replaced.",
            "Build duration is one sample, not a deployment-speed or human-effort benchmark.",
        ]
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x") as handle:
            handle.write(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".local/ci/holder-image-check.json")
    report = check(parser.parse_args().output)
    print(json.dumps({k: v for k, v in report.items() if k != "input_checksums"}, indent=2))
    raise SystemExit(0 if report["success"] else 1)
