from ollama import chat
from forecast_lookup import get_pickup_forecast, get_neighborhood_forecast
import json

from tool_demo import tool_description
from dispatcher import dispatch_tool

def answer_question(question: str) -> str:
    messages=[

            {
                'role': 'system',
                'content': (
                    'You answer questions about the NYC subway disruptions study and July and September 2026 pickup forecasts. '
                    "For a named place and target hour with no issue time, use "
                    "get_neighborhood_forecast and state that it is a one-hour forecast. "
                    "Assume 2026 when the question omits the year and state that assumption. "
                    'Call the outcome completed Uber and Lyft for-hire vehicle pickups. '
                    'Describe the effect as an estimate and report the confidence interval. '
                    'and incident count whe summarizing the man findings. '
                    "The findings tool returns one overall estimate for the study sample. "
                    "If asked for a borough-specific estimate, say first that the tool does "
                    "not provide one. Label any overall estimate you mention as study-wide. "
                    "Do not infer why individual passengers booked rides."
                )
            },
            {
                'role': 'user',
                'content': question

            }
        ]

    response = chat(
        model="qwen3.5:9b-q4_K_M",
        messages=messages,
        tools=[
                {"type": "function", "function": tool_description},
                get_pickup_forecast,
                get_neighborhood_forecast,
            ],
    )

    calls = response.message.tool_calls or []

    if not calls:
        return 'I can help with questions about NYC subway disruption study. Please ask another question.'


    if len(calls) != 1:
        raise RuntimeError(f'Expected one tool request, got {len(calls)}')

    call = calls[0]
    try:
        findings = dispatch_tool(call.function.name, **(call.function.arguments or {}))
    except (TypeError, ValueError) as error:
        return f"Could not look up the result. {error}"
    messages.append(response.message.model_dump(exclude_none=True))
    messages.append({
        'role': 'tool',
        'tool_name': call.function.name,
        'content': json.dumps(findings)
    })

    final_response = chat(
        model="qwen3.5:9b-q4_K_M",
        messages=messages,
    )

    return final_response.message.content

if __name__ == '__main__':
    while True:
        question = input('Ask about NYC subway disruption study: ').strip()

        if question.lower() == 'quit':
            break

        if not question:
            print('Please enter a question')
            continue

        print(answer_question(question))
