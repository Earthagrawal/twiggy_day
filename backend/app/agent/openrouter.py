"""Translate OpenRouter streaming tool calls into the existing Genie turn loop."""

import json
import uuid

import httpx
from google.genai import types


class OpenRouterTurn:
    def __init__(self, settings, instruction, history, tools):
        self.key = settings.openrouter_api_key.strip()
        self.model = settings.openrouter_model
        self.cost = 0.0
        self.messages = [{"role": "system", "content": instruction}]
        for entry in history:
            self.messages.append({
                "role": "assistant" if entry.role == "model" else "user",
                "content": "".join(p.text or "" for p in entry.parts),
            })
        self.tools = [
            {"type": "function", "function": {
                "name": tool["name"], "description": tool.get("description", ""),
                "parameters": tool["inputSchema"],
            }}
            for tool in tools if tool["name"] != "place_order"
        ]

    def record_result(self, call_id, result):
        self.messages.append({
            "role": "tool", "tool_call_id": call_id,
            "content": json.dumps(result, ensure_ascii=False),
        })

    async def stream(self):
        payload = {
            "model": self.model, "messages": self.messages, "tools": self.tools,
            "stream": True, "stream_options": {"include_usage": True},
            "temperature": 0.2, "provider": {"require_parameters": True},
        }
        calls = {}
        text = []
        usage = {}
        finished = False
        async with httpx.AsyncClient(timeout=60) as client:
            async with client.stream(
                "POST", "https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.key}"}, json=payload,
            ) as response:
                if response.is_error:
                    raise RuntimeError(f"OpenRouter request failed (HTTP {response.status_code}).")
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    value = line[5:].strip()
                    if value == "[DONE]":
                        break
                    chunk = json.loads(value)
                    if chunk.get("error"):
                        raise RuntimeError("OpenRouter interrupted the response.")
                    usage = chunk.get("usage") or usage
                    for choice in chunk.get("choices") or []:
                        if choice.get("finish_reason") in ("stop", "tool_calls"):
                            finished = True
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            text.append(delta["content"])
                            yield types.Part.from_text(text=delta["content"])
                        for part in delta.get("tool_calls") or []:
                            call = calls.setdefault(part["index"], {
                                "id": "", "type": "function", "function": {"name": "", "arguments": ""},
                            })
                            call["id"] = part.get("id") or call["id"]
                            for field in ("name", "arguments"):
                                call["function"][field] += (part.get("function") or {}).get(field) or ""
        if not finished:
            raise RuntimeError("Incomplete OpenRouter response. Check your cart before retrying.")
        self.input_tokens = usage.get("prompt_tokens") or 0
        self.output_tokens = usage.get("completion_tokens") or 0
        self.cost += usage.get("cost") or 0
        if calls:
            self.messages.append({"role": "assistant", "content": "".join(text) or None,
                                  "tool_calls": list(calls.values())})
            for call in calls.values():
                call["id"] = call["id"] or f"call_{uuid.uuid4().hex}"
                fn = call["function"]
                yield types.Part(function_call=types.FunctionCall(
                    id=call["id"], name=fn["name"], args=json.loads(fn["arguments"] or "{}"),
                ))
