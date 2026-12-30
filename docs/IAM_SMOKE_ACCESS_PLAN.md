# Temporary Bedrock smoke identity — manual setup

Date: 2026-12-30. Nothing in this plan has been created in AWS. The existing `hiver-console` CLI profile resolves to the account root identity and must not be used for inference.

## Prepared policy

`docs/iam/hiver-bedrock-smoke-policy.json` permits only `bedrock:InvokeModel` on `arn:aws:bedrock:ap-south-1::foundation-model/openai.gpt-oss-20b-1:0`. Converse uses this action. IAM Access Analyzer `ValidatePolicy` ran in `ap-south-1` and returned **zero findings**. It is a read-only policy validation call, not an IAM change or model invocation.

## Manual console steps

1. In IAM > Policies > Create policy > JSON, use the prepared policy file and name it `HiverBedrockSmokeInvoke`.
2. In IAM > Users > Create user, create `hiver-bedrock-smoke` with console access, a unique temporary password, required password reset at first sign-in, and MFA. Do not create an access key.
3. Attach only `HiverBedrockSmokeInvoke` and AWS managed `SignInLocalDevelopmentAccess` to that user. The managed policy is required by `aws login` for IAM identities. Review the resulting permissions before saving.
4. Sign out of the root console session. Sign in as the new IAM user in a separate private browser window, including the first-password change and MFA registration.
5. On the local machine, run `aws login --profile hiver-smoke`, choose `ap-south-1` and the new IAM user. Run `aws sts get-caller-identity --profile hiver-smoke` and ensure the ARN contains `user/hiver-bedrock-smoke`, not `root`.
6. Share only the profile name with the assistant. No passwords, access keys, session tokens or cached credential files.
7. After the approved test, run `aws logout --profile hiver-smoke`, then remove the temporary IAM user and custom policy in the console after checking no other attachments remain.

The prior user instruction prohibits AWS provisioning by the assistant. These are steps for the account owner to review and perform manually; no IAM change has been made. The live test also remains blocked on verified Mumbai pricing, boto3 installation and a count-before-send ledger. Authorized Bedrock inference calls used: **0/3**.
