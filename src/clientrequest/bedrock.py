"""Claude on Amazon Bedrock (work2), called with the invoke-only profile `clientrequest`. The screenshot is sent as an image block;
Bedrock does not keep prompts or images."""
from __future__ import annotations
import os


def model(model_id: str, profile: str, region: str, max_tokens: int = 4000):
    for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        os.environ.pop(k, None)  # dead keys in a shell profile would override the profile
    import boto3
    from botocore.config import Config
    c = boto3.Session(profile_name=profile, region_name=region).client("bedrock-runtime", config=Config(read_timeout=120, retries={"max_attempts": 2}))

    def call(prompt: str, image: bytes | None) -> str:
        content = ([{"image": {"format": "png", "source": {"bytes": image}}}] if image else []) + [{"text": prompt}]
        r = c.converse(modelId=model_id, messages=[{"role": "user", "content": content}], inferenceConfig={"maxTokens": max_tokens, "temperature": 0.2})
        return r["output"]["message"]["content"][0]["text"]
    return call
