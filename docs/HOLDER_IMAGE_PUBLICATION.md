# Publish the checked holder image

The holder needs a registry manifest digest before its Pod or admission proposal can be finalized. A local Docker image ID can identify a configuration or a manifest, depending on the image store. Resolve the actual exported objects before treating that ID as either. `scripts/publish_holder_image.py` connects the checked local image to one new repository owned by the current original writer action.

## Prepare the exact destination

The command requires the retained original selection, a current generation-three `writers_fenced` action, the unchanged checked image and committed publication code. It checks the image's input hashes against its original Git source and current bytes, then verifies the cached Linux/amd64 image ID and source/build labels. A temporary local export verifies the configuration, uncompressed layers and, when present, the exact OCI manifest and compressed layer digests. Build reports contain public metadata and may retain their producer's 0644 mode; private plans and attempts remain 0600.

```sh
PYTHONPATH=.:src .venv/bin/python scripts/publish_holder_image.py \
  --prepare \
  --image-report .local/ci/holder-creation/local-holder-image.json
```

Preparation authenticates the existing operator, checks the proposed repository absent and saves a private reviewed plan. It creates no AWS resource. The destination is `idp/holders/<original-action-id>`, separate from service and existing Terraform image repositories. The plan fixes region, account, action, source, image ID, immutable tag, AES256 encryption and ownership tags. A pre-existing repository refuses; it is never silently adopted.

For the recreated account, pass `--preparation initial` on both prepare and publish. The default remains the historical recovery selection, with no fallback. The publisher now uses the maintained catalog factory so the shared-catalog address, owner, revision and original OID remain checked on later guards. The new plan also pins preparation mode and selection scope; changing either refuses before repository creation/upload. Existing historical plans and attempts remain immutable rather than being converted.

Local regression checks pass 83 cases, including ten new publisher cases. Full source verification and a concrete new-account proposal remain pending at this preparation checkpoint. No new repository, registry authorization, upload or holder is created by these checks. [Preparation receipt](../evidence/aws-rebuild/holder-publication/preparation.json).

The subsequent recreated-account [source verification and native proposal](../evidence/aws-rebuild/holder-publication/README.md) now pass: 4,031 hosted Python cases/49 Terraform mocks/28 container checks, all 415 source inputs, the actual eleven-layer content chain and unchanged catalog. The [one-use publication window](NEW_ACCOUNT_HOLDER_PUBLICATION.md) has eleven isolated controller tests and actual read-only preflight. Its fresh canonical plan will be created only after approval and matched to the earlier immutable proposal; the existing thirty-minute publish limit remains unchanged. The subsequent explicitly approved new-account publication succeeds once and its independent readback passes; [actual receipt](../evidence/aws-rebuild/holder-publication/publication-verification.json).

## Publish once and read the result

Pass the returned review hash within thirty minutes:

```sh
PYTHONPATH=.:src .venv/bin/python scripts/publish_holder_image.py \
  --publish <review-sha256> \
  --image-report .local/ci/holder-creation/local-holder-image.json
```

The command rechecks the original catalog and operator, retained plan bytes, private directory and exclusive lock. It saves dispatch before repository creation, records the returned repository identity and creation time, and independently reads back that identity and its tags. It then records one `linux/amd64` push invocation before starting Docker; the Docker API must support single-platform push (1.46 or later).

ECR authorization is checked for the expected registry and expiry. The token appears only in memory and an owned temporary Docker configuration with mode 0600, removed on exit. No login command adds credentials to the user's permanent Docker configuration or credential helper. Neither authorization nor passwords enter arguments, attempt journals or evidence. The token itself is a reusable capability until expiry; removing the local file does not revoke it. [AWS authentication and push documentation](https://docs.aws.amazon.com/AmazonECR/latest/userguide/docker-push-ecr-image.html).

After push, a fresh `BatchGetImage` response must match the exact repository and immutable tag. Its returned manifest bytes must hash to the returned digest, use a supported single-image format and reference the checked local configuration digest. When the local store exposes an OCI manifest, its exact digest and media type must match too. The resulting private `result.json` contains the immutable image reference. [AWS manifest API](https://docs.aws.amazon.com/AmazonECR/latest/APIReference/API_BatchGetImage.html).

## Preserve uncertain writes

The canonical directory is `.local/cloud/holder-images/<binding-sha256>/`. Its private plan, attempt and result stay with the original action. Unknown files, replaced locks/directories, changed plans and changed attempt bytes refuse. The filesystem lock coordinates cooperating local operators; it cannot exclude another AWS administrator.

A missing create or push reply is not permission to retry. The dispatched attempt remains consumed, even if the external resource exists or the request failed before reaching AWS. Reinvoking publication refuses instead of creating replacement history or deleting resources. A later reconciliation needs review of the retained original attempt. The [first actual failed push and proposed recovery](HOLDER_PUSH_RECOVERY.md) preserve that boundary and correct the earlier configuration-ID assumption. One recorded Docker invocation can perform its own internal network retries; the journal does not claim a single wire request or cancel an in-flight upload.

This command creates only the dedicated artifact repository and publishes the checked image. It installs no holder, Pod, Secret, admission revision, permission or writer barrier, admits no proof and deletes no resource. The reserved gate remains unproven. Actual publication results and exact-source verification belong in the [evidence index](../evidence/service-deletions/README.md). Final shared teardown requires fresh explicit approval.

## Historical original-account result

The first push fails and its record stays consumed. After explicit approval of one additional invocation, the corrected single-platform push succeeds. [Independent readback](../evidence/service-deletions/holder-registry-published-check.json) verifies both the exact immutable tag and manifest digest, the original repository incarnation and the unchanged first-attempt hash. The observed manifest is `sha256:fc14ad8e05f8582fc9f4dd5637e65024ce61f6fbb644ceb46d8b746d8ec18b99`, while configuration is `sha256:be7e0e8a9a4d445577530caeeee542a62f08f46c1688c0c069ae41b1b91d4918`. All eleven local layers verify. This publishes the artifact; actual holder execution remains separate.

## Recreated-account result

November 2, 2026: the owner-approved window creates its own action-owned repository and pushes the previously verified `b260349` image once. Independent reads verify manifest `sha256:1d57cd6a1a277d0149eb32a7407dd33189967cce8d1b28a75fe039b3d1a5c50e`, configuration `sha256:0689de4c7bf67243b9b9ff556e3cc02cad078722742f2f2681f9c3e05b544ac7`, repository identity/tags/encryption and availability/sizes of all eleven remote layers. Both this approval and its canonical attempt remain consumed; no old-account attempt is reassigned. All twenty-five catalog row sets stay unchanged, with one reserved action and zero proofs. [Scope and limits](NEW_ACCOUNT_HOLDER_PUBLICATION.md#actual-execution-and-independent-readback).
