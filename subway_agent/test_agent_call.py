from local_agent import answer_question

test_cases = [
    (
        "What was the study-wide pickup estimate?",
        "Report about 18.06 additional completed for-hire vehicle pickups per hour.",
    ),
    (
        "What was the pickup estimate for Brooklyn?",
        "Say that the saved findings lack a separate Brooklyn estimate.",
    ),
    (
        "How do I make banana bread?",
        "Respond with the study-scope message.",
    ),
]

for question, expected in test_cases:
    print(f"\nQuestion: {question}")
    print(f"Expected: {expected}")
    print(f"Actual:   {answer_question(question)}")