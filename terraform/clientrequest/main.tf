# ClientRequest phase 1 (work2): one IAM user for the Mac watcher that may only call the Claude and Amazon Nova models on Bedrock. Nothing bills while idle;
# drafts cost about 1 to 3 cents each. iteration.001 adds the rules (SSM) and read-only access to Fred's notes. The access key is created by scripts/create-key.py (never in Terraform state).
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
# ---------- iteration.001: rules in SSM (Terraform creates the defaults once; Fred changes them in the ClientRequest UI) ----------
locals {
  default_rules = {
    "sql"      = "{\"does\": \"draft\", \"kind\": \"sql\", \"about\": \"Draft the current request as SQL\"}"
    "program"  = "{\"does\": \"draft\", \"kind\": \"program\", \"about\": \"Draft the current request as a Python program\"}"
    "react"    = "{\"does\": \"draft\", \"kind\": \"react\", \"about\": \"Draft the current request as a React UI\"}"
    "manual"   = "{\"does\": \"when\", \"mode\": \"manual\", \"about\": \"Draft only when Fred types a dot (.)\"}"
    "auto"     = "{\"does\": \"when\", \"mode\": \"auto\", \"about\": \"Draft as soon as a request appears\"}"
    "postgres" = "{\"does\": \"instruct\", \"applies_to\": [\"sql\"], \"text\": \"Use PostgreSQL syntax, and add indexes for the joins.\", \"about\": \"SQL drafts in PostgreSQL\"}"
    "default"  = "{\"does\": \"list\", \"items\": [\"manual\"], \"about\": \"The rules every session starts with\"}"
  }
}
resource "aws_ssm_parameter" "rule" {
  for_each = local.default_rules
  name     = "/clientrequest/rules/${each.key}"
  type     = "String"
  value    = each.value
  lifecycle { ignore_changes = [value] }
  tags = { "costaware:component" = "rules" }
}
data "aws_dynamodb_table" "notes" { name = "dailynotes" }
resource "aws_iam_user_policy" "rules_and_notes" {
  name = "rules-and-notes"
  user = aws_iam_user.mac.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Sid = "RulesReadWrite", Effect = "Allow", Action = ["ssm:GetParametersByPath", "ssm:GetParameter", "ssm:PutParameter", "ssm:DeleteParameter"],
      Resource = ["arn:aws:ssm:us-east-1:${data.aws_caller_identity.me.account_id}:parameter/clientrequest/rules", "arn:aws:ssm:us-east-1:${data.aws_caller_identity.me.account_id}:parameter/clientrequest/rules/*"] },
      { Sid      = "AskTheDailySuite", Effect = "Allow", Action = ["events:PutEvents"],
        Resource = "arn:aws:events:us-east-1:${data.aws_caller_identity.me.account_id}:event-bus/daily-suite",
      Condition = { StringEquals = { "events:source" = ["clientrequest"] } } },
      { Sid = "ReadFredsNotesOnly", Effect = "Allow", Action = ["dynamodb:Query"], Resource = data.aws_dynamodb_table.notes.arn,
      Condition = { "ForAllValues:StringEquals" = { "dynamodb:LeadingKeys" = ["USER#fred"] } } },
    ]
  })
}
output "user" {
  value = aws_iam_user.mac.name
}
