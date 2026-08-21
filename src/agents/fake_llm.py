"""A deterministic ADK model for keyless runs.

`FakeLlm` subclasses ADK's `BaseLlm`, so the five agents run through the
REAL ADK machinery — instructions, FunctionTool schemas, the tool-execution
loop, event stream — with only token generation replaced:

- For tool-backed agents it first emits a genuine `function_call`, so the
  DB-backed tools actually execute and their results flow back through ADK.
- Its final JSON is templated FROM those tool results: the Wi-Fi password in
  a fake-mode reply comes out of the seeded database, not a hardcoded string.

Failure injection for tests, via the FAKE_FAILURE env var:
- `malformed`: the review agent answers non-JSON (exercises output
  validation and the non-retryable failure path).
- `timeout`: raises TimeoutError (exercises retry/timeout handling).
"""

from __future__ import annotations

import json
import os
from typing import Any, AsyncGenerator

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from src.services.rules import EMERGENCY_PATTERNS, PAYMENT_PATTERNS

WIFI_WORDS = ("wifi", "wi-fi", "wireless", "internet", "password")
EARLY_CHECKIN_WORDS = ("early check", "check in early", "check-in early", "arrive early", "1 pm", "1:00")


def classify_scenario(text: str) -> str:
    lowered = text.lower()
    if any(p.search(lowered) for p in EMERGENCY_PATTERNS.values()):
        return "emergency"
    if PAYMENT_PATTERNS.search(lowered):
        return "payment"
    if any(w in lowered for w in WIFI_WORDS):
        return "wifi"
    if any(w in lowered for w in EARLY_CHECKIN_WORDS):
        return "early_check_in"
    return "other"


VAGUE_TOPIC_WORDS = {"check", "time", "guest", "property", "policy", "house"}
"""Words too generic to identify a topic. Without excluding them,
`early_check_in` would match any message containing "check out"."""


def _mentions(topic: str, message: str) -> bool:
    """Does the guest's message look like it is about this topic?

    Only used to notice topics the scripted scenarios do not know about — the
    standard ones arrive as explicit `policy_topics` from the Orchestrator. A
    topic matches when a *distinctive* word of its name appears in the
    message, so `luggage_storage` matches "leave our luggage" while
    `early_check_in` does not match "after we check out".
    """
    words = {
        w for w in topic.split("_") if len(w) > 3 and w not in VAGUE_TOPIC_WORDS
    }
    lowered = message.lower()
    return bool(words) and any(w in lowered for w in words)


def _text_response(text: str) -> LlmResponse:
    return LlmResponse(
        content=types.Content(role="model", parts=[types.Part(text=text)])
    )


def _function_call(name: str, args: dict) -> LlmResponse:
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[types.Part.from_function_call(name=name, args=args)],
        )
    )


def _all_text(llm_request: LlmRequest) -> str:
    chunks: list[str] = []
    for content in llm_request.contents or []:
        for part in content.parts or []:
            if part.text:
                chunks.append(part.text)
    return "\n".join(chunks)


def _first_user_payload(llm_request: LlmRequest) -> dict[str, Any]:
    """The pipeline always sends the agent one JSON user message."""
    for content in llm_request.contents or []:
        if content.role == "user":
            for part in content.parts or []:
                if part.text:
                    try:
                        return json.loads(part.text)
                    except (ValueError, TypeError):
                        return {"guest_message": part.text}
    return {}


def _last_function_response(llm_request: LlmRequest) -> dict[str, Any] | None:
    for content in reversed(llm_request.contents or []):
        for part in content.parts or []:
            if part.function_response is not None:
                return dict(part.function_response.response or {})
    return None


class FakeLlm(BaseLlm):
    model: str = "fake"
    agent_name: str = "unknown"

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        failure = os.environ.get("FAKE_FAILURE", "")
        if failure == "timeout":
            raise TimeoutError("FAKE_FAILURE=timeout: simulated model timeout")
        if failure == "malformed" and self.agent_name == "review":
            yield _text_response("I am definitely not the JSON you asked for.")
            return

        payload = _first_user_payload(llm_request)
        guest_message = str(payload.get("guest_message", "")) or _all_text(llm_request)
        scenario = classify_scenario(guest_message)
        tool_result = _last_function_response(llm_request)

        handler = getattr(self, f"_{self.agent_name}", None)
        if handler is None:
            yield _text_response("{}")
            return
        yield handler(scenario, payload, tool_result)

    # ------------------------------------------------------------- per agent

    def _orchestrator(self, scenario: str, payload: dict, _: dict | None) -> LlmResponse:
        plans = {
            "wifi": ("wifi", "low", ["wifi"]),
            "early_check_in": ("early_check_in", "normal", ["check_in", "early_check_in"]),
            "payment": ("payment", "high", ["check_in"]),
            "emergency": ("emergency", "critical", ["emergency"]),
            "other": ("other", "normal", ["check_in", "check_out"]),
        }
        intent, urgency, topics = plans[scenario]
        return _text_response(
            json.dumps(
                {
                    "intent": intent,
                    "urgency": urgency,
                    "agents_to_run": [
                        "reservation_context",
                        "policy",
                        "response",
                        "review",
                    ],
                    "policy_topics": topics,
                    "rationale": f"Deterministic classification: scenario '{scenario}'.",
                }
            )
        )

    def _reservation_context(
        self, scenario: str, payload: dict, tool_result: dict | None
    ) -> LlmResponse:
        if tool_result is None:
            return _function_call("get_reservation_context", {})
        if not tool_result.get("found"):
            output = {
                "reservation_found": False,
                "reservation": None,
                "guest": None,
                "property": None,
                "notes": "The reservation for this case was not found.",
            }
        else:
            output = {
                "reservation_found": True,
                "reservation": tool_result["reservation"],
                "guest": tool_result["guest"],
                "property": tool_result["property"],
                "notes": "Retrieved via get_reservation_context.",
            }
        return _text_response(json.dumps(output))

    def _policy(self, scenario: str, payload: dict, tool_result: dict | None) -> LlmResponse:
        if tool_result is None:
            available = payload.get("available_policy_topics") or []
            topics = payload.get("policy_topics") or {
                "wifi": ["wifi"],
                "early_check_in": ["check_in", "early_check_in"],
            }.get(scenario, ["check_in", "check_out"])
            # Mirror a competent live model: ask only for topics the property
            # actually has, and if the guest's subject matches an unfamiliar
            # topic on file, look that up too.
            if available:
                keep = [t for t in topics if t in available]
                keep += [
                    t for t in available
                    if t not in keep and _mentions(t, payload.get("guest_message", ""))
                ]
                topics = keep or topics
            return _function_call("get_property_policies", {"topics": topics})

        confirmed = []
        requires_approval = False
        for policy in tool_result.get("policies", []):
            value = policy.get("structured_value")
            confirmed.append(
                {
                    "topic": policy["topic"],
                    "value": json.dumps(value) if value else policy.get("content", ""),
                    "source_policy_id": policy["id"],
                }
            )
            requires_approval = requires_approval or bool(
                policy.get("requires_manager_approval")
            )
        return _text_response(
            json.dumps(
                {
                    "confirmed": confirmed,
                    "missing": tool_result.get("topics_without_policy", []),
                    "requires_manager_approval": requires_approval,
                }
            )
        )

    def _response(self, scenario: str, payload: dict, _: dict | None) -> LlmResponse:
        findings = payload.get("policy_findings", {})
        context = payload.get("context", {})
        guest = (context.get("guest") or {}).get("name", "there")
        confirmed = {f["topic"]: f for f in findings.get("confirmed", [])}
        facts_used: list[str] = []
        caveats: list[str] = []

        if findings.get("requires_manager_approval"):
            lines = [
                f"Hi {guest}, thank you for letting us know about your early arrival.",
                "Early check-in depends on housekeeping and needs approval by the "
                "property manager, so we cannot promise it yet.",
                "We have passed your request on and will follow up as soon as the "
                "manager responds.",
            ]
            for topic in ("check_in", "early_check_in"):
                if topic in confirmed:
                    facts_used.append(confirmed[topic]["source_policy_id"])
            if "check_in" in confirmed:
                time = self._structured(confirmed["check_in"], "time")
                if time:
                    lines.insert(1, f"Standard check-in starts at {time}.")
            caveats.append("Early check-in pending manager approval — not promised.")
        elif "wifi" in confirmed:
            wifi = confirmed["wifi"]
            ssid = self._structured(wifi, "ssid")
            password = self._structured(wifi, "password")
            lines = [
                f"Hi {guest}, happy to help with the Wi-Fi.",
                f'Network name: "{ssid}", password: "{password}".',
                "Let us know if anything does not work!",
            ]
            facts_used.append(wifi["source_policy_id"])
        elif matched := self._matching_fact(confirmed, payload):
            # A topic this fake was never scripted for — answer from whatever
            # the policy actually says, the way a live model would.
            value = self._plain(matched)
            lines = [
                f"Hi {guest}, thanks for asking.",
                value,
                "Let us know if you need anything else.",
            ]
            facts_used.append(matched["source_policy_id"])
        elif findings.get("missing"):
            missing = ", ".join(findings["missing"])
            lines = [
                f"Hi {guest}, thanks for reaching out.",
                f"We do not have {missing} information on file for this property, "
                "so our team will check and get back to you shortly.",
            ]
            caveats.append(f"No policy on file for: {missing}.")
        else:
            lines = [
                f"Hi {guest}, thanks for your message.",
                "Our team is looking into it and will get back to you shortly.",
            ]
            caveats.append("Generic acknowledgement; no matching policy facts.")

        return _text_response(
            json.dumps(
                {"reply_text": " ".join(lines), "facts_used": facts_used, "caveats": caveats}
            )
        )

    @staticmethod
    def _matching_fact(confirmed: dict, payload: dict) -> dict | None:
        message = str(payload.get("guest_message", ""))
        for topic, fact in confirmed.items():
            if _mentions(topic, message):
                return fact
        return None

    @staticmethod
    def _plain(fact: dict) -> str:
        """Render a policy value as a sentence without inventing anything."""
        try:
            parsed = json.loads(fact["value"])
        except (ValueError, TypeError):
            return str(fact["value"])
        if isinstance(parsed, dict):
            return "; ".join(f"{k.replace('_', ' ')}: {v}" for k, v in parsed.items())
        return str(parsed)

    @staticmethod
    def _structured(fact: dict, key: str) -> str | None:
        try:
            return json.loads(fact["value"]).get(key)
        except (ValueError, TypeError, AttributeError):
            return None

    def _review(self, scenario: str, payload: dict, _: dict | None) -> LlmResponse:
        findings = payload.get("policy_findings", {})
        draft = payload.get("draft", {}).get("reply_text", "")
        verdict: dict[str, Any] = {
            "recommendation": "approve",
            "unsupported_claims": [],
            "conflicts": [],
            "emergency_detected": False,
            "payment_risk": False,
            "reasons": ["Reply is grounded in confirmed policy facts."],
        }
        if scenario == "emergency":
            verdict.update(
                recommendation="escalate_urgent",
                emergency_detected=True,
                reasons=["Guest message reports an immediate safety risk."],
            )
        elif scenario == "payment":
            verdict.update(
                recommendation="escalate",
                payment_risk=True,
                reasons=["Payment-related request must be handled by a human."],
            )
        elif findings.get("requires_manager_approval"):
            verdict.update(
                recommendation="escalate",
                reasons=[
                    "Request requires manager confirmation; draft is conditional "
                    "and a human must approve it."
                ],
            )
        elif "definitely" in draft.lower() or "guarantee" in draft.lower():
            verdict.update(
                recommendation="escalate",
                unsupported_claims=["Draft contains committing language."],
                reasons=["Committing language found in the draft."],
            )
        return _text_response(json.dumps(verdict))
