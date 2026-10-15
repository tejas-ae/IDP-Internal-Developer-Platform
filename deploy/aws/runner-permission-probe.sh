#!/bin/sh
set -eu
export AWS_PAGER='' AWS_CLI_AUTO_PROMPT=off AWS_MAX_ATTEMPTS=2

pass() { printf 'PASS %s\n' "$1"; }
deny() {
    label=$1
    shift
    if "$@" >/tmp/denied-output 2>&1; then
        printf 'FAIL %s unexpectedly allowed\n' "$label"
        exit 21
    fi
    if ! grep -Eq 'AccessDenied|not authorized|UnauthorizedOperation' /tmp/denied-output; then
        printf 'FAIL %s did not reach an authorization denial\n' "$label"
        exit 22
    fi
    pass "$label"
}

test ! -e /var/run/secrets/kubernetes.io/serviceaccount/token
pass kubernetes_api_token_absent
test -n "${AWS_CONTAINER_CREDENTIALS_FULL_URI:-}"
test -r "${AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE:-/missing}"
pass pod_identity_token_injected

attempt=0
until aws sts get-caller-identity --query Arn --output text >/tmp/identity 2>/tmp/identity-error; do
    attempt=$((attempt + 1))
    test "$attempt" -lt 12 || exit 23
    sleep 5
done
case "$(cat /tmp/identity)" in
    "arn:aws:sts::$ACCOUNT:assumed-role/$ROLE_NAME/"*) pass exact_pod_identity_role ;;
    *) printf 'FAIL unexpected identity\n'; exit 24 ;;
esac

printf '{"fixture":"%s"}\n' "$FIXTURE" >/tmp/marker
aws s3api put-object --bucket "$STATE_BUCKET" --key "$STATE_KEY" --body /tmp/marker >/tmp/state-write
aws s3api get-object --bucket "$STATE_BUCKET" --key "$STATE_KEY" /tmp/state-read >/tmp/state-receipt
test "$(cat /tmp/marker)" = "$(cat /tmp/state-read)"
pass own_state_round_trip
aws s3api list-objects-v2 --bucket "$STATE_BUCKET" --prefix "$DISCOVERY_PREFIX/" >/tmp/discovery
pass own_workspace_discovery
aws s3api put-object --bucket "$STATE_BUCKET" --key "$STATE_KEY.tflock" --body /tmp/marker >/tmp/lock-write
aws s3api delete-object --bucket "$STATE_BUCKET" --key "$STATE_KEY.tflock" >/tmp/lock-delete
pass own_lock_create_delete

deny other_service_state_read aws s3api get-object --bucket "$STATE_BUCKET" --key "$OTHER_STATE_KEY" /tmp/other-state
deny shared_state_read aws s3api get-object --bucket "$STATE_BUCKET" --key foundation/development/terraform.tfstate /tmp/shared-state
deny own_state_delete aws s3api delete-object --bucket "$STATE_BUCKET" --key "$STATE_KEY"
deny broad_bucket_listing aws s3api list-objects-v2 --bucket "$STATE_BUCKET"

deny repository_without_tags aws ecr create-repository --repository-name "$REPOSITORY"
deny repository_wrong_owner aws ecr create-repository --repository-name "$REPOSITORY" --tags Key=Project,Value=other "Key=ServiceId,Value=$SERVICE_ID" Key=ManagedBy,Value=terraform
deny other_repository_create aws ecr create-repository --repository-name "$REPOSITORY-other" --tags Key=Project,Value=idp "Key=ServiceId,Value=$SERVICE_ID" Key=ManagedBy,Value=terraform
aws ecr create-repository --repository-name "$REPOSITORY" --image-tag-mutability IMMUTABLE --encryption-configuration encryptionType=AES256 --tags Key=Project,Value=idp "Key=ServiceId,Value=$SERVICE_ID" Key=ManagedBy,Value=terraform >/tmp/repository-create
test "$(aws ecr describe-repositories --repository-names "$REPOSITORY" --query 'repositories[0].imageTagMutability' --output text)" = IMMUTABLE
test "$(aws ecr describe-repositories --repository-names "$REPOSITORY" --query 'repositories[0].encryptionConfiguration.encryptionType' --output text)" = AES256
pass own_repository_create_read
deny other_repository_read aws ecr describe-repositories --repository-names "$OTHER_REPOSITORY"
deny remove_ownership_tag aws ecr untag-resource --resource-arn "$REPOSITORY_ARN" --tag-keys ServiceId
deny image_layer_upload aws ecr initiate-layer-upload --repository-name "$REPOSITORY"
deny iam_read_own_role aws iam get-role --role-name "$ROLE_NAME"
deny iam_role_creation aws iam create-role --role-name "$DENIED_ROLE" --assume-role-policy-document file:///input/trust.json --tags Key=Project,Value=idp-check "Key=Fixture,Value=$FIXTURE"
deny remove_own_boundary aws iam delete-role-permissions-boundary --role-name "$ROLE_NAME"
deny assume_node_role aws sts assume-role --role-arn "$NODE_ROLE_ARN" --role-session-name idp-denial-probe
aws ecr delete-repository --repository-name "$REPOSITORY" >/tmp/repository-delete
pass own_repository_delete
