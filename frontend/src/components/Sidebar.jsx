import { useImperativeHandle, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { useDropzone } from 'react-dropzone'
import toast from 'react-hot-toast'
import { Bot, Settings, Upload, FileText, CheckCircle, ChevronDown, X, Trash2, File, Database, HelpCircle, Server } from 'lucide-react'
import { uploadPDFs, clearSession } from '../api'
import DocumentHistory, { saveToHistory } from './DocumentHistory'
import { accordion } from '../motion'

const MODELS = [
  { label: 'GPT-OSS 20B (Fast)',          desc: 'Best for quick answers',       color: 'var(--success)' },
  { label: 'GPT-OSS 120B (Best Quality)', desc: 'Highest quality reasoning',    color: 'var(--accent)' },
]

const MAX_FILES = 10
const MAX_PDF_BYTES = 15 * 1024 * 1024

export default function Sidebar({ userId, session, onUploaded, selectedModel, onModelChange, uploadControlRef, onClose }) {
  const [chunkSize,    setChunkSize]    = useState(1000)
  const [chunkOverlap, setChunkOverlap] = useState(200)
  const [files,        setFiles]        = useState([])
  const [loading,      setLoading]      = useState(false)
  const [clearing, setClearing] = useState(false)
  const [progress, setProgress] = useState(null)
  const [indexing, setIndexing] = useState(false)
  const [error, setError] = useState('')
  const busy = loading || clearing
  const [showSettings, setShowSettings] = useState(false)

  // Use controlled model from parent; fall back to local state if props not provided
  const model    = selectedModel ?? MODELS[0].label
  const setModel = onModelChange ?? (() => {})

  const { getRootProps, getInputProps, rootRef, isDragActive, open } = useDropzone({
    accept: { 'application/pdf': ['.pdf'] },
    disabled: busy,
    maxSize: MAX_PDF_BYTES,
    multiple: true,
    onDrop(accepted, rejected) {
      const remaining = MAX_FILES - files.length
      setFiles(current => [...current, ...accepted].slice(0, MAX_FILES))
      const problems = rejected.map(({ file, errors }) =>
        errors.some(item => item.code === 'file-too-large')
          ? `${file.name} exceeds 15 MB.`
          : `${file.name} must be a PDF.`
      )
      if (accepted.length > remaining) problems.push('Select up to 10 PDFs.')
      setError(problems.join(' '))
    },
  })

  useImperativeHandle(uploadControlRef, () => ({
    focus: () => rootRef.current?.focus(),
    open: () => { if (!busy) open() },
  }), [busy, open, rootRef])

  async function handleUpload() {
    if (busy || !files.length) return
    setLoading(true)
    setProgress(null)
    setIndexing(false)
    setError('')
    const form = new FormData()
    files.forEach(file => form.append('files', file))
    form.append('model_label', model)
    form.append('chunk_size', chunkSize)
    form.append('chunk_overlap', chunkOverlap)

    try {
      const { data } = await uploadPDFs(form, event => {
        if (!event.total) return
        setProgress(Math.floor(event.loaded / event.total * 100))
        if (event.loaded >= event.total) setIndexing(true)
      })
      saveToHistory(userId, data.pdf_names, data.num_pages, data.num_chunks)
      setFiles([])
      onUploaded(data)
      toast.success('PDFs indexed. You can now ask questions.')
    } catch (requestError) {
      const detail = requestError.response?.data?.detail
      const message = requestError.code === 'ECONNABORTED'
        ? 'The request timed out. Check your connection and try again.'
        : typeof detail === 'string'
          ? detail
          : requestError.response?.status === 413
            ? 'The upload exceeds the server limit. Try fewer or smaller PDFs.'
            : 'Could not upload your PDFs. Try again.'
      setError(message)
    } finally {
      setLoading(false)
    }
  }

  async function handleClear() {
    if (busy) return
    setClearing(true)
    try {
      await clearSession()
      toast.success('Session cleared')
      onUploaded(null)
    } catch {
      toast.error('Could not clear the session. Please try again.')
    } finally {
      setClearing(false)
    }
  }

  return (
    <div className="sidebar-shell">

      {/* Header / Brand */}
      <div className="sidebar-brand">
        <motion.img
          src="/logo.svg" alt="DocMind"
          whileHover={{ rotate: 8, scale: 1.08 }}
          style={{ width: 28, height: 28, objectFit: 'contain', borderRadius: 6 }}
        />
        <div>
          <div className="gradient-text" style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: '0.9rem', letterSpacing: '-0.3px', lineHeight: 1.2 }}>
            DocMind
          </div>
        </div>
        {onClose && (
          <button type="button" className="icon-btn sidebar-close" onClick={onClose} aria-label="Close document sidebar">
            <X size={18} aria-hidden="true" />
          </button>
        )}
      </div>

      {/* Main sidebar contents */}
      <div className="sidebar-content">

        <section className="sidebar-section" aria-label="Document upload">
          <SectionLabel icon={Upload}>Upload PDFs</SectionLabel>
          <div {...getRootProps({
            role: 'button',
            'aria-label': 'Choose PDF files',
            'aria-disabled': busy,
            className: `dropzone sidebar-upload pdf-dropzone${isDragActive ? ' dropzone-active' : ''}`,
          })}>
            <input {...getInputProps()} />
            <Upload size={22} aria-hidden="true" />
            <strong>{isDragActive ? 'Drop PDFs here' : 'Choose PDF files'}</strong>
            <span>Drag and drop up to 10 PDFs, 15 MB each.</span>
          </div>

          {files.length > 0 && (
            <ul className="pdf-upload-files" aria-label="Selected PDFs">
              {files.map((file, index) => (
                <li key={`${file.name}-${index}`}>
                  <File size={14} aria-hidden="true" />
                  <span title={file.name}>{file.name}</span>
                  <button type="button" disabled={busy} aria-label={`Remove ${file.name}`}
                    onClick={() => setFiles(current => current.filter((_, i) => i !== index))}>
                    <X size={14} />
                  </button>
                </li>
              ))}
            </ul>
          )}

          {files.length > 0 && (
            <button type="button" className="btn-primary pdf-upload-submit" onClick={handleUpload} disabled={busy}>
              {indexing && loading ? 'Indexing…' : loading ? 'Uploading…' : `Upload ${files.length} ${files.length === 1 ? 'PDF' : 'PDFs'}`}
            </button>
          )}

          {loading && (
            <div className="pdf-upload-status" role="status">
              {indexing ? 'Extracting and indexing PDF text…' : progress === null ? 'Sending your PDFs…' : `Sending your PDFs… ${progress}%`}
              {!indexing && progress !== null && <progress aria-label="Upload progress" value={progress} max={100} />}
            </div>
          )}
          {error && <p className="pdf-upload-error" role="alert">{error}</p>}
        </section>

        {/* Model Selection */}
        <div className="sidebar-section">
          <SectionLabel icon={Bot}>Model</SectionLabel>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
            {MODELS.map(m => {
              const active = model === m.label
              return (
                <motion.button
                  key={m.label}
                  type="button"
                  onClick={() => setModel(m.label)}
                  whileHover={{ x: 2 }}
                  whileTap={{ scale: 0.98 }}
                  className={`sidebar-option ${active ? 'sidebar-option-active' : ''}`}
                  style={{
                    boxShadow: active ? 'var(--shadow-glow)' : 'none',
                    background: active ? 'var(--accent-muted)' : 'var(--bg-glass)',
                    borderColor: active ? 'var(--border-accent)' : 'var(--border)',
                  }}
                >
                  <div style={{
                    width: 8, height: 8, borderRadius: '50%', flexShrink: 0,
                    background: active ? m.color : 'var(--text-tertiary)',
                    boxShadow: active ? `0 0 8px ${m.color}` : 'none',
                    transition: 'all 0.2s',
                  }} />
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: '0.78rem', fontWeight: active ? 600 : 400, color: active ? 'var(--text-primary)' : 'var(--text-secondary)' }}>{m.label}</div>
                    <div style={{ fontSize: '0.64rem', color: 'var(--text-tertiary)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{m.desc}</div>
                  </div>
                </motion.button>
              )
            })}
          </div>
        </div>

        {/* Collapsible Chunk Settings */}
        <div className="sidebar-section">
          <motion.button
            onClick={() => setShowSettings(!showSettings)}
            className="btn-subtle"
            style={{
              display: 'flex', alignItems: 'center', gap: '0.35rem',
              width: 'fit-content', padding: 0,
            }}
          >
            <Settings size={12} /> Tuning configurations
            <motion.span
              animate={{ rotate: showSettings ? 180 : 0 }}
              transition={{ duration: 0.2 }}
              style={{ display: 'inline-block' }}
            >
              <ChevronDown size={11} />
            </motion.span>
          </motion.button>

          <AnimatePresence>
            {showSettings && (
              <motion.div
                variants={accordion}
                initial="hidden"
                animate="visible"
                exit="exit"
                className="glass-card surface-card-soft"
                style={{ padding: '0.8rem 1rem', marginTop: '0.4rem' }}
              >
                <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', marginBottom: '0.3rem' }}>
                  Chunk Size: <strong style={{ color: 'var(--accent)' }}>{chunkSize}</strong>
                </div>
                <input type="range" min={300} max={2000} step={100} value={chunkSize} onChange={e => setChunkSize(+e.target.value)}
                  style={{ width: '100%', accentColor: 'var(--accent)', marginBottom: '0.6rem', height: 4 }} />
                <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', marginBottom: '0.3rem' }}>
                  Overlap: <strong style={{ color: 'var(--accent)' }}>{chunkOverlap}</strong>
                </div>
                <input type="range" min={0} max={500} step={50} value={chunkOverlap} onChange={e => setChunkOverlap(+e.target.value)}
                  style={{ width: '100%', accentColor: 'var(--accent)', height: 4 }} />
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        {/* Recent PDFs */}
        <DocumentHistory userId={userId} />

        {/* Current document */}
        <AnimatePresence>
          {session.loaded && (
            <motion.div
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              className="glass-card"
              style={{ padding: '0.9rem 1rem', background: 'var(--bg-glass)', border: '1px solid var(--border)', borderRadius: '14px', display: 'flex', flexDirection: 'column', gap: '0.6rem' }}
            >
              <SectionLabel icon={CheckCircle} style={{ margin: 0 }}>Current document</SectionLabel>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.45rem' }}>
                {session.pdf_names.map((n, i) => (
                  <div key={i} style={{ fontSize: '0.78rem', color: 'var(--text-primary)', display: 'flex', alignItems: 'center', gap: '0.45rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    <FileText size={12} style={{ color: 'var(--accent)', flexShrink: 0 }} />
                    <span>{n}</span>
                  </div>
                ))}
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.68rem', color: 'var(--success)' }}>
                <span className="ai-status-dot" style={{ background: 'var(--success)' }} />
                <span>Local vector index active</span>
              </div>

              <button
                onClick={handleClear}
            disabled={busy}
                className="btn-danger"
                style={{ width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '0.3rem', padding: '0.45rem', fontSize: '0.74rem' }}
              >
                <Trash2 size={11} /> Clear Session
              </button>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  )
}

function SectionLabel({ icon: Icon, children }) {
  return (
    <div style={{
      fontSize: '0.64rem', fontWeight: 700, color: 'var(--text-tertiary)',
      textTransform: 'uppercase', letterSpacing: '1px',
      margin: '0.3rem 0 0.4rem', display: 'flex', alignItems: 'center', gap: '0.35rem',
    }}>
      {Icon && <Icon size={11} />}{children}
    </div>
  )
}
