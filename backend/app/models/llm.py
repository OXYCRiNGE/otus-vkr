"""Text generation and validated structured model output."""
from pydantic import BaseModel, ValidationError
from app.models.transport import ModelResponseError, ModelTransport


def generation_details(result, max_tokens):
    details={"max_tokens":max_tokens}
    usage=result.get("usage")
    if isinstance(usage,dict):
        for key in ("prompt_tokens","completion_tokens","total_tokens"):
            value=usage.get(key)
            if type(value) is int and value>=0:
                details[key]=value
    return details


class LLMClient:
    def __init__(self, transport: ModelTransport, *, vllm_extensions=True):
        self.transport = transport
        self.vllm_extensions = vllm_extensions

    def _generate(self, messages: list[dict], max_tokens=512, schema=None):
        if type(max_tokens) is not int or not 1 <= max_tokens <= 2048:
            raise ValueError("Invalid output token limit")
        if not messages:
            raise ValueError("Empty messages")
        payload = {
            "model": self.transport.model, "messages": messages,
            "temperature": 0, "max_tokens": max_tokens,
        }
        if self.vllm_extensions:
            payload["chat_template_kwargs"]={"enable_thinking":False}
        if schema is not None:
            payload["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "structured_output", "strict": True, "schema": schema}}
        result = self.transport.request("POST", "/v1/chat/completions", payload)
        details=generation_details(result,max_tokens)
        try:
            choice = result["choices"][0]
            content = choice["message"]["content"]
            finish = choice["finish_reason"]
        except (KeyError, IndexError, TypeError):
            raise ModelResponseError("Invalid generation envelope",code="invalid_envelope",
                                     details=details) from None
        details["finish_reason"]=finish if isinstance(finish,str) and finish in (
            "stop","length","content_filter","tool_calls","function_call","abort") else "unknown"
        if finish!="stop":
            raise ModelResponseError("Incomplete generation",code="incomplete_generation",
                                     details=details)
        if not isinstance(content,str) or not content.strip():
            raise ModelResponseError("Empty or invalid generation",code="empty_content",
                                     details=details)
        return content,details

    def complete(self, messages: list[dict], max_tokens=512, schema=None):
        content,_=self._generate(messages,max_tokens,schema)
        return content

    def structured(self, messages, output_type: type[BaseModel], max_tokens=1024):
        content,details=self._generate(messages,max_tokens,output_type.model_json_schema())
        try:
            return output_type.model_validate_json(content)
        except ValidationError as exc:
            # Never include validation messages, input values, or dynamic field locations.
            known={"json_invalid","missing","extra_forbidden","string_too_long","string_too_short",
                   "too_long","too_short","literal_error","int_type","string_type","list_type",
                   "greater_than_equal","less_than_equal","value_error","model_type",
                   "model_attributes_type","int_parsing","bool_type","dict_type"}
            errors=exc.errors(include_url=False,include_context=False,include_input=False)
            kinds=sorted({e["type"] if e["type"] in known else "other" for e in errors})
            details.update(error_count=exc.error_count(),validation_types=",".join(kinds))
            raise ModelResponseError("Structured output validation failed",
                code="schema_validation",details=details) from None
