
import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

api_key = os.getenv("VFT_API_KEY")

if not api_key:
    raise RuntimeError("VFT_API_KEY is not loaded")

client = OpenAI(
    api_key=api_key,
    base_url="https://api.vft.ir/v1",
    timeout=90,
)

response = client.chat.completions.create(
    model="Qwen3.8-27b",
    messages=[
        {"role": "user", "content": "Reply with exactly: API_OK"}
    ],
    temperature=0,
    max_tokens=50,
)

print(response.choices[0].message.content)
