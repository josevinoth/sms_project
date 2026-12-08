import ollama

response = ollama.chat(
    model='gemma3:1b',
    messages=[
        {
            'role': 'user',
            'content': 'Explain what an asset management system is in simple words.'
        }
    ]
)

print(response['message']['content'])