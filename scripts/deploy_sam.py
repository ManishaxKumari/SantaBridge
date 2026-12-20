"""Preview/prepare a SAM change set; never execute it without explicit approval."""

from __future__ import annotations

import argparse
import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool-id", required=True, help="Existing Cognito pool ID")
    parser.add_argument("--client-id", required=True, help="Existing public Cognito app client ID")
    parser.add_argument("--allowed-origin", action="append", required=True, help="Exact HTTPS SPA origin; repeat for each branch")
    parser.add_argument("--stack-name", default="santabridge-api")
    parser.add_argument("--profile", help="Optional existing AWS CLI profile")
    parser.add_argument("--expected-account-id", help="Required for AWS operations; prevents using the wrong AWS account")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--prepare-change-set", action="store_true", help="Upload package and create a CloudFormation change set without executing it")
    modes.add_argument("--execute-change-set", action="store_true", help="Execute a named change set after separate user approval")
    parser.add_argument("--change-set-name", help="Required with --execute-change-set; exact reviewed change set name/ARN")
    args = parser.parse_args()

    if not args.pool_id.startswith("ap-south-1_"):
        parser.error("--pool-id must identify the existing ap-south-1 Cognito pool")
    allowed_local = {"http://localhost:5173", "http://127.0.0.1:5173"}
    if any(
        origin.endswith("/") or not (origin.startswith("https://") or origin in allowed_local)
        for origin in args.allowed_origin
    ):
        parser.error("Allowed origins must be exact HTTPS origins (or localhost for development), without trailing slashes")
    sam = shutil.which("sam") or "sam"

    parameters = [
        f"ParameterKey=CognitoUserPoolId,ParameterValue={args.pool_id}",
        f"ParameterKey=CognitoAppClientId,ParameterValue={args.client_id}",
        "ParameterKey=CoreTableName,ParameterValue=SantaBridgeCore",
        "ParameterKey=PrivateTableName,ParameterValue=SantaBridgePrivate",
        f"ParameterKey=AllowedOrigins,ParameterValue={','.join(args.allowed_origin)}",
    ]
    print("Target: ap-south-1")
    print("Existing resources: SantaBridgeCore, SantaBridgePrivate, Cognito pool/client")
    print("Allowed origins:", ", ".join(args.allowed_origin))
    if not args.prepare_change_set and not args.execute_change_set:
        print("Preview only; no AWS calls made. Add --prepare-change-set to stage a reviewed change set.")
        return 0

    if args.execute_change_set and not args.change_set_name:
        print("--change-set-name is required with --execute-change-set.", file=sys.stderr)
        return 2
    if not args.expected_account_id or not args.expected_account_id.isdigit():
        print("--expected-account-id with the numeric account ID is required for AWS operations.", file=sys.stderr)
        return 2

    aws = shutil.which("aws")
    if not aws:
        print("AWS CLI not found. Install/configure AWS CLI before deployment.", file=sys.stderr)
        return 2
    profile_args = ["--profile", args.profile] if args.profile else []
    identity = subprocess.run(
        [aws, "sts", "get-caller-identity", "--region", "ap-south-1", "--output", "json", *profile_args],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    if identity.returncode:
        print("Could not verify AWS identity. Check the configured CLI profile/session.", file=sys.stderr)
        return identity.returncode
    account_id = json.loads(identity.stdout).get("Account")
    if account_id != args.expected_account_id:
        print("Active AWS account does not match --expected-account-id; deployment stopped.", file=sys.stderr)
        return 2
    print(f"Verified AWS account: {account_id}")
    for table_name in ("SantaBridgeCore", "SantaBridgePrivate"):
        result = subprocess.run(
            [aws, "dynamodb", "describe-table", "--table-name", table_name,
             "--region", "ap-south-1", "--output", "json", *profile_args],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        if result.returncode:
            print(f"Existing table {table_name} could not be verified; deployment stopped.", file=sys.stderr)
            return result.returncode
        table = json.loads(result.stdout).get("Table", {})
        keys = {item.get("AttributeName"): item.get("KeyType") for item in table.get("KeySchema", [])}
        definitions = {item.get("AttributeName"): item.get("AttributeType") for item in table.get("AttributeDefinitions", [])}
        if keys != {"PK": "HASH", "SK": "RANGE"} or definitions.get("PK") != "S" or definitions.get("SK") != "S":
            print(f"Existing table {table_name} does not have the expected string PK/SK design; deployment stopped.", file=sys.stderr)
            return 2
        print(f"Verified existing table: {table_name}")

    if args.execute_change_set:
        command = [aws, "cloudformation", "execute-change-set", "--stack-name", args.stack_name,
                   "--change-set-name", args.change_set_name, "--region", "ap-south-1"]
        if args.profile:
            command.extend(["--profile", args.profile])
        print("Executing reviewed change set:", args.change_set_name)
        return subprocess.run(command, cwd=ROOT, check=False).returncode

    if not shutil.which("sam"):
        print("AWS SAM CLI not found. Install SAM CLI first.", file=sys.stderr)
        return 2
    template = ROOT / ".aws-sam" / "build" / "template.yaml"
    if not template.exists():
        print("Built template missing; run scripts/prepare_deployment.py first.", file=sys.stderr)
        return 2
    command = [
        sam, "deploy", "--template-file", ".aws-sam/build/template.yaml",
        "--stack-name", args.stack_name, "--region", "ap-south-1",
        "--capabilities", "CAPABILITY_IAM",
        "--s3-bucket", "santabridge-sam-artifacts-367429572487-ap-south-1",
        "--s3-prefix", "santabridge-api/" + args.stack_name,
        "--no-execute-changeset",
    ]
    if args.profile:
        command.extend(["--profile", args.profile])
    command.extend(["--parameter-overrides", *parameters])
    print("Preparing change set only; no CloudFormation resource changes will execute.")
    print("Command:", shlex.join(command))
    return subprocess.run(command, cwd=ROOT, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
