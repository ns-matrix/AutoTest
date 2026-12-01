const fs = require('fs');
const path = require('path');

const llmConfigPath = path.join(__dirname, '..', 'llm-config.json');

const DEFAULT_LLM_CONFIG = {
  provider: process.env.LLM_PROVIDER || 'ollama',
  baseUrl: process.env.LLM_BASE_URL || process.env.OLLAMA_BASE_URL || 'http://127.0.0.1:11434',
  model: process.env.LLM_MODEL || process.env.OLLAMA_MODEL || 'qwen2.5:3b',
  apiKey: process.env.LLM_API_KEY || '',
  timeoutMs: Math.max(10000, Number(process.env.LLM_TIMEOUT_MS || 120000)),
  maxTokens: Math.max(256, Number(process.env.LLM_MAX_TOKENS || 1600))
};

function getLLMConfig() {
  try {
    const saved = JSON.parse(fs.readFileSync(llmConfigPath, 'utf8'));
    return { ...DEFAULT_LLM_CONFIG, ...saved };
  } catch {
    return { ...DEFAULT_LLM_CONFIG };
  }
}

function setLLMConfig(next) {
  const current = getLLMConfig();
  const safe = {
    provider: ['ollama', 'openai-compatible'].includes(next.provider) ? next.provider : current.provider,
    baseUrl: String(next.baseUrl || current.baseUrl).trim().replace(/\/$/, ''),
    model: String(next.model || (next.provider === 'openai-compatible' ? 'auto' : current.model)).trim(),
    apiKey: typeof next.apiKey === 'string' && next.apiKey.trim() ? next.apiKey.trim() : current.apiKey,
    timeoutMs: Math.max(10000, Math.min(300000, Number(next.timeoutMs || current.timeoutMs))),
    maxTokens: Math.max(256, Math.min(8192, Number(next.maxTokens || current.maxTokens)))
  };
  fs.writeFileSync(llmConfigPath, JSON.stringify(safe, null, 2));
  return safe;
}

function extractJson(raw) {
  const s = String(raw || '').replace(/```(?:json)?/gi, '').replace(/```/g, '').trim();
  const a = s.indexOf('{');
  const b = s.lastIndexOf('}');
  if (a < 0 || b < a) {
    throw new Error('LLM did not return a JSON object: ' + s.slice(0, 250));
  }
  return JSON.parse(s.slice(a, b + 1));
}

async function askLLM(messages, temperature = 0.1) {
  const cfg = getLLMConfig();
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), cfg.timeoutMs);
  try {
    if (cfg.provider === 'ollama') {
      const r = await fetch(`${cfg.baseUrl.replace(/\/$/, '')}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: controller.signal,
        body: JSON.stringify({
          model: cfg.model,
          stream: false,
          format: 'json',
          messages,
          options: { temperature, num_predict: cfg.maxTokens },
          keep_alive: '10m'
        })
      });
      if (!r.ok) throw new Error(`Ollama HTTP ${r.status}: ${await r.text()}`);
      const data = await r.json();
      return data.message?.content || '{}';
    }

    const headers = { 'Content-Type': 'application/json' };
    if (cfg.apiKey) headers.Authorization = `Bearer ${cfg.apiKey}`;
    const endpoint = cfg.baseUrl.endsWith('/chat/completions')
      ? cfg.baseUrl
      : `${cfg.baseUrl.replace(/\/$/, '')}/chat/completions`;

    const request = async (model, jsonMode = true) =>
      fetch(endpoint, {
        method: 'POST',
        headers,
        signal: controller.signal,
        body: JSON.stringify({
          model,
          messages,
          temperature,
          max_tokens: cfg.maxTokens,
          ...(jsonMode ? { response_format: { type: 'json_object' } } : {})
        })
      });

    let activeModel = cfg.model || 'auto';
    let r = await request(activeModel, true);
    let errText = '';
    if (!r.ok && [502, 503, 429].includes(r.status)) {
      await new Promise(res => setTimeout(res, 1500));
      r = await request(activeModel, true);
    }
    if (!r.ok) {
      errText = await r.text();
      if (/model_not_found|not in the catalog|use ['"]?auto['"]?|available list/i.test(errText) && activeModel.toLowerCase() !== 'auto') {
        activeModel = 'auto';
        r = await request(activeModel, true);
        if (!r.ok) errText = await r.text();
        else {
          cfg.model = 'auto';
          try {
            fs.writeFileSync(llmConfigPath, JSON.stringify({ ...getLLMConfig(), model: 'auto' }, null, 2));
          } catch {}
        }
      }
      if (!r.ok && /response_format|json_object/i.test(errText)) {
        r = await request(activeModel, false);
      } else if (!r.ok) {
        throw new Error(`OpenAI-compatible API HTTP ${r.status}: ${errText}`);
      }
    }
    if (!r.ok) throw new Error(`OpenAI-compatible API HTTP ${r.status}: ${await r.text()}`);
    const data = await r.json();
    const content = data.choices?.[0]?.message?.content;
    if (!content) {
      throw new Error('OpenAI-compatible API returned no assistant message content. Check the selected model and endpoint.');
    }
    return content;
  } catch (err) {
    if (err.name === 'AbortError') {
      throw new Error(`LLM request timed out after ${cfg.timeoutMs} ms. Increase timeout or use a faster model/provider.`);
    }
    throw err;
  } finally {
    clearTimeout(timeout);
  }
}

module.exports = {
  getLLMConfig,
  setLLMConfig,
  extractJson,
  askLLM
};
