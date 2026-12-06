import axios from 'axios'

const BASE = import.meta.env.VITE_API_URL || '/api'
const api  = axios.create({ baseURL: BASE })

// ── Session ID — unique per browser, persisted in localStorage ───────────────
function getSessionId() {
  let id = localStorage.getItem('docmind_session_id')
  if (!id) {
    id = crypto.randomUUID()
    localStorage.setItem('docmind_session_id', id)
  }
  return id
}

export const getSessionId_ = getSessionId  // export for use in components

// ── API calls ─────────────────────────────────────────────────────────────────
export const pingBackend = () => api.get('/ping')

export const uploadPDFs = (formData) => {
  formData.append('session_id', getSessionId())
  return api.post('/upload', formData, {
    timeout: 120000, // 2 minutes for large PDFs
    onUploadProgress: (progressEvent) => {
      const percentCompleted = Math.round((progressEvent.loaded * 100) / progressEvent.total)
      // Can emit progress events if needed
    }
  }).catch(error => {
    // Enhance error messages
    if (error.code === 'ECONNREFUSED' || error.code === 'ERR_NETWORK') {
      throw new Error('Cannot connect to backend server. Please check if the server is running.')
    }
    if (error.code === 'ETIMEDOUT' || error.code === 'ECONNABORTED') {
      throw new Error('Upload timed out. Your PDF may be too large (max 15MB).')
    }
    if (error.response?.status === 413) {
      throw new Error('PDF file is too large. Maximum size is 15MB.')
    }
    if (error.response?.status === 400) {
      throw new Error(error.response?.data?.detail || 'Invalid file format. Please upload a PDF.')
    }
    if (error.response?.status === 500) {
      throw new Error('Server error while processing PDF. Please try again.')
    }
    throw error
  })
}

export const sendChat = (data) =>
  api.post('/chat', { ...data, session_id: getSessionId() })

export const streamChat = (data, onToken, onSources, onDone, onError) => {
  const BASE = import.meta.env.VITE_API_URL || '/api'

  // Use fetch with POST for SSE since EventSource only supports GET
  const ctrl = new AbortController()
  fetch(`${BASE}/chat/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...data, session_id: getSessionId() }),
    signal: ctrl.signal,
  }).then(async res => {
    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop()
      for (const line of lines) {
        if (line.startsWith('data: ')) {
          try {
            const msg = JSON.parse(line.slice(6))
            if (msg.type === 'token')   onToken(msg.token)
            // Server may include a real `confidence` (1-5) alongside sources.
            // Pass it through so ChatTab can show the LLM-judge score instead
            // of the old sources.length heuristic.
            if (msg.type === 'sources') onSources(msg.sources, msg.confidence)
            if (msg.type === 'done')    onDone()
            if (msg.type === 'error')   onError(msg.message)
          } catch {}
        }
      }
    }
  }).catch(e => { if (e.name !== 'AbortError') onError(e.message) })

  return () => ctrl.abort()  // returns cancel function
}

export const getSummary = () =>
  api.post('/summarize', { session_id: getSessionId() })

export const getStudyNotes = () =>
  api.post('/study-notes', { session_id: getSessionId() })

export const getSuggestedQuestions = () =>
  api.post('/suggest-questions', { session_id: getSessionId() })

export const runEvaluation = (questions) =>
  api.post('/evaluate', { questions, session_id: getSessionId() })

export const getSession = () =>
  api.get(`/session/${getSessionId()}`)

export const clearSession = () =>
  api.delete(`/session/${getSessionId()}`)

export const getModels = () => api.get('/models')
