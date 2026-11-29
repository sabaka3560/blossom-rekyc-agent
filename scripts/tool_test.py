"""Check that the India-route models can do tool calling through the Strands Agents SDK."""
import sys
from strands import Agent, tool
from strands.models import BedrockModel

@tool
def pan_status(token: str) -> str:
    """Return the PAN status for a masked PAN token."""
    return f"{token}: inoperative (not linked to Aadhaar) [simulated source]"

for mid in ["in.moonshotai.kimi-k3", "in.anthropic.claude-haiku-4-5-20251001-v1:0"]:
    try:
        agent = Agent(model=BedrockModel(model_id=mid, region_name="ap-south-1", max_tokens=400), tools=[pan_status], callback_handler=None,
                      system_prompt="You are a KYC investigator. Use tools; answer in one sentence.")
        r = agent("What is the status of PAN_TOKEN_0007? Use the tool.")
        calls = r.metrics.tool_metrics if hasattr(r, 'metrics') else {}
        print("OK  ", mid, "| tools used:", list(calls.keys()) if calls else '?', "|", str(r).strip()[:160])
    except Exception as e:
        print("FAIL", mid, type(e).__name__, str(e)[:240])
