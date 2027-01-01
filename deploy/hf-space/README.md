---
title: APEX BI API
emoji: 📊
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
license: mit
---

# APEX BI API (Public Multi-User Mode)

Deterministic FastAPI analytics engine powering [https://apex-bi.vercel.app](https://apex-bi.vercel.app).

Set these **Space Variables / Secrets** in Hugging Face Space Settings:
- `APEX_ENV=production`
- `APEX_PUBLIC_MODE=true`
- `PORT=7860`
- `APEX_CORS_ORIGINS=https://apex-bi.vercel.app`
- `LLM_PROVIDER=gemini` (or `disabled` for BYOK-only)
- *(Optional Secret)* `GEMINI_API_KEY=<your key>` — visitors can also paste their own Gemini key per browser tab without saving it on the server.
