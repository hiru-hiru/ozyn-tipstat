# Draft email to Tipstat (Hirthik sends this; not sent by Claude)

Subject: Product Engineer take-home: which model will graders use?

Hi,

I'm working on the "One approval, one run" take-home and have a quick question about grading.

My agent works with any OpenAI-compatible chat API (OpenAI, OpenRouter, Groq, Ollama, vLLM, and others). It is configured with three environment variables:

- LLM_BASE_URL: the API address
- LLM_API_KEY: the key
- LLM_MODEL: the model name

I'm developing and testing with a locally hosted open model. When you run the evals and the hidden set, which model and provider will you use? Will you supply your own endpoint and key, or should I recommend one? If you have a preferred model, I'd like to run the public evals on it before I submit.

Thanks,
Hirthik
