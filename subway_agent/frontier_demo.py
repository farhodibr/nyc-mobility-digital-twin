from openai import BadRequestError, OpenAI

client = OpenAI()
try:
    response = client.responses.create(
        model="gpt-6.2-astra",
        input="Reply with exactly: OpenAI is working.",
    )
except BadRequestError as error:
    print("Status:", error.response.status_code)
    print("Content type:", error.response.headers.get("content-type"))
    print("Request ID present:", bool(error.request_id))
else:
    print(response.output_text)