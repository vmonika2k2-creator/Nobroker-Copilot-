import ollama
def answer(question, chunks):
    ctx = "\n---\n".join(chunks)
    r = ollama.chat(model="qwen2.5:7b", options={"temperature": 0.1}, messages=[
      {"role":"system","content":open("prompts/system_prompt.md").read()},
      {"role":"user","content":f"CONTEXT:\n{ctx}\n\nQUESTION: {question}"}])
    return r["message"]["content"]