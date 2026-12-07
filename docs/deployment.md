# Simple Deployment Guide

This app deploys to AWS using automated GitHub Actions. Choose either staging or production environment.

## What You Need
- AWS account
- Domain name 

## Setup Steps

### 1. Install Tools
- Install [OpenTofu](https://opentofu.org/docs/intro/install/)
- Optionally install [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)

### 2. Choose Your Environment
Navigate to either:
- `terraform/config/staging` (for testing)
- `terraform/config/production` (for live app)

### 3. Configure AWS Settings
1. Run `tofu init` to set up the directory
2. Edit `main.tf` with your AWS details
3. Optionally edit `variables.tf` for custom settings

### 4. Deploy Infrastructure
1. **First deployment**: Comment out the `asap_pdf` module in `main.tf`
2. Run `tofu plan` then `tofu apply` to create basic AWS resources
3. Run `tofu state migrate` to move settings to AWS
4. **Second deployment**: Uncomment the `asap_pdf` module
5. Run `tofu plan` then `tofu apply` again to create remaining resources

**Note**: This step can take a while, especially for database setup. If it hangs on certificate validation, check that DNS records were created in Route53.

### 5. Build Images
After infrastructure is ready, container images need to be built and uploaded to AWS (done manually or through GitHub Actions).

The Rails app image is built on Docker Hardened Images, which aren't public. To build it locally, run `docker login dhi.io` with Docker Hub credentials first. See [Hardened Container Image](hardened-container-image.md).

## GitHub Actions Deployment

After setting up your AWS infrastructure, you can deploy automatically using GitHub Actions.

### Triggering Deployments
Deployments can be triggered by:
- **Automatic**: Merging into `dev` (staging) or `main` (production) branches
- **Manual**: Using GitHub's workflow_dispatch feature

### Required Environment Variables
Set these variables in your GitHub repository settings for each environment:

| Name | Description | Example |
|------|-------------|---------|
| AWS_ACCOUNT_ID | Your AWS account ID | 073165201938 |
| AWS_REGION | AWS region for deployment | us-east-1 |
| AWS_ROLE_ARN | ARN of your GitHub AWS IAM role | arn:aws:iam::123456789:role/github-actions |
| ECR_REPOSITORY_LAMBDA_DOCUMENT_INFERENCE | ECR repo for document inference Lambda | asap-pdf-lambda-document-inference-staging |
| ECS_CLUSTER | ECS cluster name | asap-pdf-staging-app |
| ECS_SERVICE | ECS service name | asap-pdf-staging-app |
| FUNCTION_NAME_LAMBDA_DOCUMENT_INFERENCE | Document inference Lambda function name | asap-pdf-document-inference-staging |

The Rails app's ECR repository isn't a variable. The `build_app` job derives it from the environment as `asap-pdf-<environment>-app`.

### Required Secrets

| Name | Where | Description |
|------|-------|-------------|
| AWS_ROLE_ARN | Environment secret, in each environment | Same value as the `AWS_ROLE_ARN` variable. The shared build workflow reads the role from secrets, not variables. |
| DOCKER_HUB_USERNAME | Organization secret, shared with this repository | Docker Hub user for pulling Docker Hardened Images from `dhi.io` |
| DOCKER_HUB_READONLY_TOKEN | Organization secret, shared with this repository | Read-only Docker Hub token for the same user |

### Additional LLM-evaluation-related Variables (Staging Only)

| Name | Description | Example |
|------|-------------|---------|
| ECR_REPOSITORY_LAMBDA_EVAL | ECR repo for evaluation Lambda | asap-pdf-evaluation-staging |
| ECR_REPOSITORY_LAMBDA_EVAL_DOCUMENT_INFERENCE | ECR repo for eval document inference | asap-pdf-document-inference-evaluation-staging |
| FUNCTION_NAME_LAMBDA_EVAL | Evaluation Lambda function name | asap-pdf-evaluation-staging |
| FUNCTION_NAME_LAMBDA_EVAL_DOCUMENT_INFERENCE | Eval document inference Lambda name | asap-pdf-document-inference-evaluation-staging |

### What Happens During Deployment
The "Deploy to AWS" workflow (`.github/workflows/deploy.yml`) runs three jobs:

1. **`determine_environment`** picks `staging` (for `dev`) or `prod` (for `main`), or the environment chosen in a manual run.
2. **`build_app`** builds the Rails app image and pushes it to ECR, tagged with the commit SHA. It calls the shared [`ecr-build-push.yaml`](https://github.com/codeforamerica/github-actions/blob/main/.github/workflows/ecr-build-push.yaml) workflow, pinned to a commit SHA, which:
   - Logs in to `dhi.io` with the Docker Hub secrets to pull the base images.
   - Assumes `AWS_ROLE_ARN` to push to ECR.
   - Fails if the tag already exists. The repository is also immutable.
   - Pushes a single-platform image with no attestations, so Amazon Inspector can scan it.
3. **`deploy`** runs after `build_app`:
   - Builds and pushes the document inference Lambda image and updates the Lambda function.
   - Sets the SSM version parameter (`/asap-pdf/<environment>/app/version`) to the commit SHA.
   - Runs `tofu apply` in `terraform/config/<environment>`, which deploys that image to ECS.

## Important Notes
- Staging and production use separate AWS accounts for complete isolation
- Production environment has higher availability features
- Route53 domain management simplifies the setup process