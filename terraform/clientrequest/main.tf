# ClientRequest phase 1 (work2): one IAM user for the Mac watcher that may only call the Claude and Amazon Nova models on Bedrock. Nothing bills while idle;
# drafts cost about 1 to 3 cents each. The access key is created by scripts/create-key.py (never in Terraform state).
terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.0" }
  }
  backend "s3" {}
}
provider "aws" {
  region  = "us-east-1"
  profile = var.aws_profile
  default_tags {
    tags = {
      "costaware:system"    = "clientrequest"
      "costaware:component" = "mac-watcher"
      "managed-by"          = "terraform"
      "repo"                = "ClientRequest"
    }
  }
}
variable "aws_profile" {
  description = "AWS CLI profile for work2 (admin profile, for Terraform only)"
  type        = string
  default     = "website-deploy"
}
data "aws_caller_identity" "me" {}
resource "aws_iam_user" "mac" {
  name = "clientrequest-mac"
}
resource "aws_iam_user_policy" "claude_only" {
  name = "invoke-claude-only"
  user = aws_iam_user.mac.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid    = "ClaudeAndNovaOnBedrock"
      Effect = "Allow"
      Action = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
      Resource = [
        "arn:aws:bedrock:us-east-1:${data.aws_caller_identity.me.account_id}:inference-profile/global.anthropic.claude-*",
        "arn:aws:bedrock:us-east-1:${data.aws_caller_identity.me.account_id}:inference-profile/us.anthropic.claude-*",
        "arn:aws:bedrock:*::foundation-model/anthropic.claude-*",
        "arn:aws:bedrock:::foundation-model/anthropic.claude-*",
        # Amazon Nova, used until the Anthropic use-case form is submitted for work2 (config.json chooses the models)
        "arn:aws:bedrock:us-east-1:${data.aws_caller_identity.me.account_id}:inference-profile/us.amazon.nova-*",
        "arn:aws:bedrock:*::foundation-model/amazon.nova-*",
      ]
    }]
  })
}
output "user" {
  value = aws_iam_user.mac.name
}
