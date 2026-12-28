from google.genai import types

from lead_agent.cache import Cache
from lead_agent.clients.llm import FORGOTTEN, GeminiClient


def test_forget_inputs_keeps_the_models_calls_and_drops_what_we_sent(tmp_path):
    chat = GeminiClient("test-key", "gemini-3.8-flash", None, Cache(tmp_path)).new_chat("system", [])
    chat.history = [
        types.Content(role="user", parts=[types.Part.from_text(text="step 1 prompt with search results")]),
        types.Content(
            role="model", parts=[types.Part.from_function_call(name="read_page", args={"url": "u"})]
        ),
        types.Content(
            role="user",
            parts=[types.Part.from_function_response(name="read_page", response={"output": "page text"})],
        ),
    ]
    chat.forget_inputs()

    assert chat.history[0].parts[0].text == FORGOTTEN
    assert chat.history[1].parts[0].function_call.args == {"url": "u"}
    assert chat.history[2].parts[0].function_response.response == {"output": FORGOTTEN}
