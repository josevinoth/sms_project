import ollama

response = ollama.embed(
    model='nomic-embed-text',
    input='What are unassigned assets?'
)

embedding = response['embeddings'][0]

print("Embedding generated successfully!")
print("Vector dimensions:", len(embedding))
print("First 10 values:", embedding[:10])