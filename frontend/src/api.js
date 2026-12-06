import axios from 'axios'

const BASE = import.meta.env.VITE_API_URL || '/api'
const api = axios.create({ baseURL: BASE })
let readToken = async () => null

export function configureAuth(getToken) {
  readToken = getToken
}

async function authHeaders() {
  const token = await readToken()
  if (!token) throw new Error('Please sign in again.')
  return { Authorization: `Bearer ${token}` }
}

api.interceptors.request.use(async config => {
  if (config.url !== '/ping' && config.url !== '/models') {
    Object.assign(config.headers, await authHeaders())
  }
  return config
})

export const pingBackend = () => api.get('/ping')
export const uploadPDFs = (formData, onUploadProgress) =>
  api.post('/upload', formData, { timeout: 120000, onUploadProgress })
export const sendChat = data => api.post('/chat', data)

export function streamChat(data, onToken, onSources, onDone, onError) {
  const controller = new AbortController()

  async function readStream() {
    const response = await fetch(`${BASE}/chat/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...await authHeaders() },
      body: JSON.stringify(data),
      signal: controller.signal,
    })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      const detail = [error.detail, error.error].find(value => typeof value === 'string')
      throw new Error(detail || `Chat failed (HTTP ${response.status}).`)
    }
    if (!response.headers.get('content-type')?.includes('text/event-stream') || !response.body) {
      throw new Error('The server did not return a chat stream.')
    }

    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
    let buffer = ''
    let completed = false
    try {
      while (true) {
        const { done, value } = await reader.read()
        if (done) throw new Error('The chat stream ended before the answer finished.')
        buffer += value
        const lines = buffer.split('\n')
        buffer = lines.pop()
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          const message = JSON.parse(line.slice(6))
          if (message.type === 'token') onToken(message.token)
          if (message.type === 'sources') onSources(message.sources, message.confidence)
          if (message.type === 'error') throw new Error(message.message)
          if (message.type === 'done') {
            completed = true
            onDone()
            return
          }
        }
      }
    } finally {
      if (!completed) await reader.cancel().catch(() => {})
      reader.releaseLock()
    }
  }

  readStream().catch(error => {
    if (!controller.signal.aborted) onError(error.message)
  })
  return () => controller.abort()
}

export const getSummary = () => api.post('/summarize')
export const getStudyNotes = () => api.post('/study-notes')
export const getSuggestedQuestions = () => api.post('/suggest-questions')
export const runEvaluation = questions => api.post('/evaluate', { questions }, { timeout: 180000 })
export const getSession = () => api.get('/session')
export const clearSession = () => api.delete('/session')
export const getModels = () => api.get('/models')
