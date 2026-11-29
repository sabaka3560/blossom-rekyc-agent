"""One-off check that our AWS account can call the India-route Bedrock models we plan to use.
Sends a single short 'hi' to each model with a 200-token cap (cost: a fraction of a rupee per model).
Run:  python aws_testing/hi_test.py
"""
import boto3, time

REGION = "ap-south-1"
MODELS = [
    "in.openai.gpt-5.6-terra",   # main reasoning model
    "in.openai.gpt-5.6-luna",    # fast, cheap model
    "in.moonshotai.kimi-k3",     # fallback and judge
    "in.anthropic.claude-sonnet-5",
    "in.anthropic.claude-haiku-4-5-20251001-v1:0",
]

client = boto3.client("bedrock-runtime", region_name=REGION)

for model in MODELS:
    t0 = time.time()
    try:
        r = client.converse(
            modelId=model,
            messages=[{"role": "user", "content": [{"text": "Reply with just: hi from Mumbai"}]}],
            inferenceConfig={"maxTokens": 200},
        )
        text = "".join(c.get("text", "") for c in r["output"]["message"]["content"]).strip()
        u = r.get("usage", {})
        print(f"OK    {model:28s} {time.time()-t0:5.1f}s  in={u.get('inputTokens')} out={u.get('outputTokens')}  reply={text!r}")
    except Exception as e:
        print(f"FAIL  {model:28s} {type(e).__name__}: {str(e)[:220]}")
