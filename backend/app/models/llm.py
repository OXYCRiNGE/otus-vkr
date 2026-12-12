"""Text generation and validated structured model output."""
from pydantic import BaseModel, ValidationError
from app.models.transport import ModelResponseError, ModelTransport


class LLMClient:
    def __init__(self, transport: ModelTransport):
        self.transport = transport

    def complete(self, messages: list[dict], max_tokens=512, schema=None):
        if type(max_tokens) is not int or not 1 <= max_tokens <= 2048:
            raise ValueError("Invalid output token limit")
        if not messages:
            raise ValueError("Empty messages")
        payload = {
            "model": self.transport.model, "messages": messages,
            "temperature": 0, "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        if schema is not None:
            payload["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "structured_output", "strict": True, "schema": schema}}
        result = self.transport.request("POST", "/v1/chat/completions", payload)
        try:
            choice = result["choices"][0]
            content = choice["message"]["content"]
            if (choice["finish_reason"] != "stop" or not isinstance(content, str)
                or not content.strip()):
                raise ValueError()
            return content
        except (KeyError, IndexError, TypeError, ValueError):
            raise ModelResponseError("Invalid or incomplete generation") from None

    def structured(self, messages, output_type: type[BaseModel], max_tokens=1024):
        content = self.complete(messages, max_tokens, output_type.model_json_schema())
        try:
            return output_type.model_validate_json(content)
        except ValidationError:
            raise ModelResponseError("Structured output validation failed") from None
