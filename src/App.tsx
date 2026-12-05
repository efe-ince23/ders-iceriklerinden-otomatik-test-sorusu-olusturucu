import { useCallback, useEffect, useRef, useState } from 'react'
import type { ChangeEvent, DragEvent } from 'react'
import { AlertCircle, ArrowRight, BookOpen, Check, FileText, GraduationCap, Loader2, LogIn, Sparkles, UploadCloud, User, X, RotateCcw } from 'lucide-react'
import { ApiConnectionError, checkHealth, deleteQuestions, deleteUploadedFile, generateQuestions, getCurrentUser, getQuestionExplanations, getQuestionsByDocument, getStoredToken, getTopicsByDocument, getUserHistory, loginUser, logoutUser, registerUser, storeToken, submitTest, uploadFile } from './services/api'
import type { AuthUser, FileMetadata, GenerateQuestionsResponse, QuestionDetail, QuestionLevel, TestHistoryResponse, TestResult, TopicResponse } from './services/api'

const acceptedExtensions = ['.pdf', '.docx', '.pptx']
const levels: QuestionLevel[] = ['Kolay', 'Orta', 'Zor']
const maxFileSizeBytes = 20 * 1024 * 1024

type BackendStatus = 'checking' | 'online' | 'offline'

interface NoticeState {
  type: 'success' | 'error'
  text: string
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024 * 1024) {
    return `${Math.max(1, Math.round(bytes / 1024))} KB`
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function App() {
  const inputRef = useRef<HTMLInputElement>(null)
  const healthControllerRef = useRef<AbortController | null>(null)
  const uploadControllerRef = useRef<AbortController | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [uploadedFile, setUploadedFile] = useState<FileMetadata | null>(null)
  const [count, setCount] = useState(10)
  const [level, setLevel] = useState<QuestionLevel>('Orta')
  const [notice, setNotice] = useState<NoticeState | null>(null)
  const [result, setResult] = useState<GenerateQuestionsResponse | null>(null)
  const [dragging, setDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [backendStatus, setBackendStatus] = useState<BackendStatus>('checking')
  const [topics, setTopics] = useState<TopicResponse[]>([])
  const [selectedTopics, setSelectedTopics] = useState<Set<string>>(new Set())
  const [topicsLoading, setTopicsLoading] = useState(false)
  const [showTopicSelector, setShowTopicSelector] = useState(false)
  const [questions, setQuestions] = useState<QuestionDetail[]>([])
  const [answers, setAnswers] = useState<Record<string, number>>({})
  const [showTest, setShowTest] = useState(false)
  const [testResult, setTestResult] = useState<TestResult | null>(null)
  const [explanations, setExplanations] = useState<Record<string, string>>({})
  const [loadingQuestions, setLoadingQuestions] = useState(false)
  const [user, setUser] = useState<AuthUser | null>(null)
  const [showAuthModal, setShowAuthModal] = useState(false)
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login')
  const [authFullName, setAuthFullName] = useState('')
  const [authEmail, setAuthEmail] = useState('')
  const [authPassword, setAuthPassword] = useState('')
  const [authLoading, setAuthLoading] = useState(false)
  const [authError, setAuthError] = useState<string | null>(null)
  const [showHistory, setShowHistory] = useState(false)
  const [history, setHistory] = useState<TestHistoryResponse | null>(null)
  const [historyLoading, setHistoryLoading] = useState(false)

  const refreshHealth = useCallback(() => {
    healthControllerRef.current?.abort()
    const controller = new AbortController()
    healthControllerRef.current = controller
    setBackendStatus('checking')

    checkHealth(controller.signal)
      .then(() => setBackendStatus('online'))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === 'AbortError') return
        setBackendStatus('offline')
      })
  }, [])

  useEffect(() => {
    refreshHealth()
    return () => {
      healthControllerRef.current?.abort()
      uploadControllerRef.current?.abort()
    }
  }, [refreshHealth])

  // Kayıtlı oturum varsa kullanıcıyı geri yükle
  useEffect(() => {
    const token = getStoredToken()
    if (!token) return
    getCurrentUser(token)
      .then(setUser)
      .catch(() => {
        storeToken(null)
        setUser(null)
      })
  }, [])

  const handleAuthSubmit = async () => {
    if (!authEmail || !authPassword) {
      setAuthError('E-posta ve şifre gereklidir.')
      return
    }
    if (authMode === 'register' && authFullName.trim().length < 2) {
      setAuthError('Lütfen adınızı ve soyadınızı girin.')
      return
    }
    setAuthLoading(true)
    setAuthError(null)
    try {
      const response = authMode === 'login'
        ? await loginUser(authEmail, authPassword)
        : await registerUser(authFullName.trim(), authEmail, authPassword)
      storeToken(response.token)
      setUser(response.user)
      setShowAuthModal(false)
      setAuthPassword('')
      setNotice({ type: 'success', text: `Hoş geldiniz, ${response.user.full_name}!` })
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Giriş işlemi başarısız.'
      setAuthError(message)
      setNotice({ type: 'error', text: message })
    } finally {
      setAuthLoading(false)
    }
  }

  const handleLogout = async () => {
    const token = getStoredToken()
    if (token) {
      await logoutUser(token)
    }
    storeToken(null)
    setUser(null)
    setShowHistory(false)
    setHistory(null)
    setNotice({ type: 'success', text: 'Oturum kapatıldı.' })
  }

  const toggleHistory = async () => {
    if (!user) return
    if (showHistory) {
      setShowHistory(false)
      return
    }
    setShowHistory(true)
    setHistoryLoading(true)
    try {
      const data = await getUserHistory(user.id)
      setHistory(data)
    } catch {
      setNotice({ type: 'error', text: 'Test geçmişi yüklenemedi.' })
    } finally {
      setHistoryLoading(false)
    }
  }

  const resetInput = () => {
    if (inputRef.current) {
      inputRef.current.value = ''
    }
  }

  // Uzantı ve boyut kontrolü sonrası dosyayı hemen backend'e yükler.
  const handleFileSelection = async (nextFile?: File) => {
    if (!nextFile) return
    const extension = `.${nextFile.name.split('.').pop()?.toLowerCase()}`
    if (!acceptedExtensions.includes(extension)) {
      resetInput()
      setNotice({ type: 'error', text: 'Lütfen PDF, DOCX veya PPTX biçiminde bir dosya seçin.' })
      return
    }
    if (nextFile.size === 0) {
      resetInput()
      setNotice({ type: 'error', text: 'Seçilen dosya boş görünüyor.' })
      return
    }
    if (nextFile.size > maxFileSizeBytes) {
      resetInput()
      setNotice({ type: 'error', text: 'Dosya boyutu 20 MB sınırını aşıyor.' })
      return
    }

    uploadControllerRef.current?.abort()
    const controller = new AbortController()
    uploadControllerRef.current = controller

    if (uploadedFile) {
      void deleteUploadedFile(uploadedFile.file_id).catch(() => {})
    }

    setFile(nextFile)
    setUploadedFile(null)
    setResult(null)
    setNotice(null)
    setUploading(true)
    setTopics([])
    setSelectedTopics(new Set())
    setShowTopicSelector(false)

    try {
      const response = await uploadFile(nextFile, controller.signal)
      setBackendStatus('online')
      setUploadedFile(response.file)
      setNotice({ type: 'success', text: response.message })
      
      // Konuları yükle
      await loadTopics(response.file.file_id)
    } catch (error: unknown) {
      if (error instanceof DOMException && error.name === 'AbortError') return
      if (error instanceof ApiConnectionError) {
        setBackendStatus('offline')
      } else {
        setBackendStatus('online')
        setFile(null)
        resetInput()
      }
      setUploadedFile(null)
      const message = error instanceof Error ? error.message : 'Dosya sunucuya yüklenemedi.'
      setNotice({ type: 'error', text: message })
    } finally {
      if (uploadControllerRef.current === controller) {
        setUploading(false)
      }
    }
  }

  const handleChange = (event: ChangeEvent<HTMLInputElement>) => {
    void handleFileSelection(event.target.files?.[0])
  }

  // Sürükle-bırak alanına bırakılan dosyayı da aynı doğrulama ve yükleme akışından geçirir.
  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    setDragging(false)
    void handleFileSelection(event.dataTransfer.files[0])
  }

  const handleRemoveFile = () => {
    uploadControllerRef.current?.abort()
    if (uploadedFile) {
      void deleteUploadedFile(uploadedFile.file_id).catch(() => {})
    }
    setUploading(false)
    setFile(null)
    setUploadedFile(null)
    setResult(null)
    setTopics([])
    setSelectedTopics(new Set())
    setNotice(null)
    resetInput()
  }

  // Dosya yüklendikten sonra konuları getir
  const loadTopics = useCallback(async (docId: string) => {
    setTopicsLoading(true)
    try {
      const response = await getTopicsByDocument(docId)

      // Eğer hiç konu yoksa, genel konu oluştur
      if (response.topics.length === 0) {
        const generalTopic = {
          id: docId, // document_id kullan
          title: 'Genel',
          summary: 'Belge içeriği',
          order_index: 0,
          level: 1,
          question_count: 0,
        }
        setTopics([generalTopic])
        setSelectedTopics(new Set([docId]))
        setShowTopicSelector(true)
        setNotice({
          type: 'success',
          text: 'Belge yüklendi. Genel içerikten soru oluşturabilirsiniz.'
        })
      } else {
        setTopics(response.topics)

        // Varsayılan olarak tüm konuları seç
        const allIds = new Set(response.topics.map(t => t.id))
        setSelectedTopics(allIds)

        setShowTopicSelector(true)
        setNotice({
          type: 'success',
          text: `${response.topics.length} konu tespit edildi. Soru oluşturmak istediğiniz konuları seçebilirsiniz.`
        })
      }
    } catch {
      // Konu yükleme hatası - genel konu ile devam et
      const generalTopic = {
        id: docId,
        title: 'Genel',
        summary: 'Belge içeriği',
        order_index: 0,
        level: 1,
        question_count: 0,
      }
      setTopics([generalTopic])
      setSelectedTopics(new Set([docId]))
      setShowTopicSelector(true)
      setNotice({
        type: 'error',
        text: 'Konu tespiti yapılamadı. Genel içerikten soru oluşturabilirsiniz.'
      })
    } finally {
      setTopicsLoading(false)
    }
  }, [])

  // Konu seçimi değiştiğinde
  const handleTopicToggle = (topicId: string) => {
    const newSelected = new Set(selectedTopics)
    if (newSelected.has(topicId)) {
      newSelected.delete(topicId)
    } else {
      newSelected.add(topicId)
    }
    setSelectedTopics(newSelected)
  }

  // Tümünü seç/kaldır
  const toggleAllTopics = () => {
    if (selectedTopics.size === topics.length) {
      setSelectedTopics(new Set())
    } else {
      setSelectedTopics(new Set(topics.map(t => t.id)))
    }
  }

  const handleGenerate = async () => {
    if (!file) {
      setNotice({ type: 'error', text: 'Devam etmek için önce bir ders materyali seçin.' })
      return
    }
    if (uploading) {
      return
    }
    if (selectedTopics.size === 0) {
      setNotice({ type: 'error', text: 'En az bir konu seçmelisiniz.' })
      return
    }

    setSubmitting(true)
    setNotice(null)
    try {
      // Sahte "Genel" konunun id'si file_id'dir; sadece gerçek konu UUID'lerini gönder
      const realTopicIds = [...selectedTopics].filter(
        (id) => id !== uploadedFile?.file_id && !/^[a-f0-9]{32}$/.test(id),
      )
      const response = await generateQuestions(
        uploadedFile ? { fileId: uploadedFile.file_id } : { file },
        count,
        level,
        realTopicIds,
      )
      setBackendStatus('online')
      setUploadedFile(response.file)
      setResult(response)
      setNotice({ type: 'success', text: response.message })

      // Soruları yükle
      if (uploadedFile) {
        await loadQuestions(uploadedFile.file_id)
      }
    } catch (error: unknown) {
      setResult(null)
      if (error instanceof ApiConnectionError) {
        setBackendStatus('offline')
      } else {
        setBackendStatus('online')
      }
      const message = error instanceof Error ? error.message : 'Soru oluşturma isteği sırasında beklenmeyen bir hata oluştu.'
      setNotice({ type: 'error', text: message })
    } finally {
      setSubmitting(false)
    }
  }

  const loadQuestions = async (documentId: string) => {
    setLoadingQuestions(true)
    try {
      const response = await getQuestionsByDocument(documentId)
      setQuestions(response.questions)
      setShowTest(true)
      setAnswers({})
      setTestResult(null)
      setExplanations({})
    } catch (error: unknown) {
      setNotice({ type: 'error', text: 'Sorular yüklenemedi.' })
    } finally {
      setLoadingQuestions(false)
    }
  }

  const handleAnswerSelect = (questionId: string, optionIndex: number) => {
    setAnswers(prev => ({ ...prev, [questionId]: optionIndex }))
  }

  const handleSubmitTest = async () => {
    if (!uploadedFile) return

    setSubmitting(true)
    try {
      const answerList = Object.entries(answers).map(([questionId, selectedOption]) => ({
        question_id: questionId,
        selected_option: selectedOption,
      }))

      const result = await submitTest(uploadedFile.file_id, answerList)
      setTestResult(result)
      setNotice({ type: 'success', text: `Test tamamlandı! Puan: ${result.score}% - ${result.grade}` })

      // AI açıklamalarını arka planda çek (başarısız olursa kayıtlı açıklamalar kalır)
      getQuestionExplanations(uploadedFile.file_id)
        .then(setExplanations)
        .catch(() => {})
    } catch (error: unknown) {
      setNotice({ type: 'error', text: 'Test gönderilemedi.' })
    } finally {
      setSubmitting(false)
    }
  }

  const handleResetTest = async () => {
    if (!uploadedFile) return
    setSubmitting(true)
    try {
      await deleteQuestions(uploadedFile.file_id)
      setQuestions([])
      setAnswers({})
      setTestResult(null)
      setExplanations({})
      setShowTest(false)
      setNotice({ type: 'success', text: 'Sorular temizlendi. Yeni soru oluşturmak için "Soru Oluştur"a basın.' })
    } catch {
      setAnswers({})
      setTestResult(null)
      setNotice({ type: 'error', text: 'Sorular temizlenemedi.' })
    } finally {
      setSubmitting(false)
    }
  }

  const handleRetakeTest = () => {
    setAnswers({})
    setTestResult(null)
  }

  const statusLabel =
    backendStatus === 'online'
      ? 'Sunucu bağlı'
      : backendStatus === 'checking'
        ? 'Sunucu kontrol ediliyor'
        : 'Sunucu çevrimdışı'

  const fileStatusText = uploading
    ? 'Sunucuya yükleniyor...'
    : uploadedFile
      ? 'Sunucuya yüklendi'
      : 'Yüklenmeye hazır'

  return (
    <main className="page-shell">
      <header className="topbar">
        <a className="brand" href="#baslangic" aria-label="Başlangıç sayfası">
          <span className="brand-mark"><BookOpen size={21} strokeWidth={2.2} /></span>
          <span className="brand-name">Ders<span>matik</span></span>
        </a>
        <div className="topbar-actions">
          {user && (
            <button className="topbar-note topbar-status-button" type="button" onClick={toggleHistory}>
              Geçmiş ({history?.total_tests ?? '…'})
            </button>
          )}
          {user ? (
            <button className="topbar-note topbar-status-button" type="button" onClick={handleLogout} title="Çıkış yap">
              <User size={14} /> {user.full_name.split(' ')[0]}
            </button>
          ) : (
            <button className="topbar-note topbar-status-button" type="button" onClick={() => setShowAuthModal(true)}>
              <LogIn size={14} /> Giriş Yap
            </button>
          )}
          <button
            className="topbar-note topbar-status-button"
            type="button"
            onClick={refreshHealth}
            title="FastAPI sunucu bağlantısını yeniden kontrol et"
          >
            <span className={`status-dot is-${backendStatus}`} /> {statusLabel}
          </button>
        </div>
      </header>

      <section className="hero" id="baslangic">
        <div className="eyebrow"><Sparkles size={14} /> DERS İÇERİKLERİNDEN AKILLI SORULAR</div>
        <h1>Ders notlarından<br /><span>iyi sorular</span> çıkarın.</h1>
        <p className="hero-copy">Ders materyalinizi yükleyin, sınavınıza uygun çoktan seçmeli sorular hazırlamaya başlayın.</p>
      </section>

      <section className="workspace" aria-label="Soru oluşturma formu">
        <div className="form-heading">
          <div className="heading-icon"><GraduationCap size={22} /></div>
          <div><h2>Yeni soru seti</h2><p>Başlamak için ders materyalinizi ekleyin.</p></div>
          <span className="step-label">01 <i /> 02</span>
        </div>

        <div className="field-label"><span>Ders materyali</span><span className="required">Gerekli</span></div>
        <div
          className={`dropzone ${dragging ? 'is-dragging' : ''} ${file ? 'has-file' : ''}`}
          onDragOver={(event) => { event.preventDefault(); setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
        >
          {file ? (
            <div className="file-selected">
              <span className="file-icon">
                {uploading ? <Loader2 className="spin" size={20} /> : <FileText size={22} />}
              </span>
              <span className="file-info">
                <strong>{file.name}</strong>
                <small>{formatFileSize(file.size)} · {fileStatusText}</small>
              </span>
              <button
                className="remove-file"
                type="button"
                aria-label="Dosyayı kaldır"
                onClick={handleRemoveFile}
              >
                <X size={18} />
              </button>
            </div>
          ) : (
            <>
              <div className="upload-icon"><UploadCloud size={25} strokeWidth={1.8} /></div>
              <div className="upload-copy"><strong>Dosyanızı buraya bırakın</strong><span>veya bilgisayarınızdan seçin</span></div>
              <button className="choose-button" type="button" onClick={() => inputRef.current?.click()}>Dosya Seç <ArrowRight size={15} /></button>
            </>
          )}
          <input ref={inputRef} type="file" accept=".pdf,.docx,.pptx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.presentationml.presentation" onChange={handleChange} hidden />
        </div>
        <div className="file-hint"><span>Desteklenen dosya türleri</span><div className="file-types"><span>PDF</span><span>DOCX</span><span>PPTX</span></div><span className="size-hint">En fazla 20 MB</span></div>

        {/* Konu Seçim Alanı */}
        {showTopicSelector && (
          <div className="topic-selector">
            <div className="topic-header">
              <div className="topic-title">
                <GraduationCap size={18} />
                <span>Konu Seçimi</span>
                <span className="topic-count">({selectedTopics.size}/{topics.length})</span>
              </div>
              <button type="button" className="topic-toggle-all" onClick={toggleAllTopics}>
                {selectedTopics.size === topics.length ? 'Tümünü Kaldır' : 'Tümünü Seç'}
              </button>
            </div>
            
            {topicsLoading ? (
              <div className="topics-loading">
                <Loader2 className="spin" size={16} />
                <span>Konular yükleniyor...</span>
              </div>
            ) : (
              <div className="topic-list">
                {topics.map((topic) => (
                  <label key={topic.id} className={`topic-item ${selectedTopics.has(topic.id) ? 'selected' : ''}`}>
                    <input
                      type="checkbox"
                      checked={selectedTopics.has(topic.id)}
                      onChange={() => handleTopicToggle(topic.id)}
                    />
                    <div className="topic-content">
                      <span className="topic-name">
                        {topic.level > 1 && <span className="topic-indent">└ </span>}
                        {topic.title}
                      </span>
                      {topic.summary && (
                        <span className="topic-summary">{topic.summary}</span>
                      )}
                    </div>
                  </label>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="divider" />
        <div className="options-grid">
          <fieldset className="option-group">
            <legend>Soru sayısı</legend>
            <div className="segmented">
              {[5, 10, 15, 20].map((n) => <button type="button" key={n} className={count === n ? 'active' : ''} aria-pressed={count === n} onClick={() => setCount(n)}>{n}</button>)}
            </div>
          </fieldset>
          <fieldset className="option-group">
            <legend>Zorluk seviyesi</legend>
            <div className="segmented level-select">
              {levels.map((item) => <button type="button" key={item} className={level === item ? 'active' : ''} aria-pressed={level === item} onClick={() => setLevel(item)}>{item}</button>)}
            </div>
          </fieldset>
        </div>

        <button className="create-button" type="button" disabled={uploading || submitting} onClick={handleGenerate}>
          {uploading || submitting ? <Loader2 className="spin" size={17} /> : <Sparkles size={17} />}
          {uploading ? 'Dosya Yükleniyor...' : submitting ? 'Gönderiliyor...' : 'Soru Oluştur'}
          <span className="button-detail">{count} soru · {level.toLocaleLowerCase('tr-TR')}</span>
          <ArrowRight className="button-arrow" size={18} />
        </button>

        {notice && (
          <div className={`notice ${notice.type === 'error' ? 'error' : ''}`} role="status">
            <span className="notice-check">
              {notice.type === 'error' ? <AlertCircle size={15} /> : <Check size={15} />}
            </span>
            <div>
              <div>{notice.text}</div>
              {(result?.file ?? uploadedFile) && notice.type === 'success' && (
                <div className="notice-meta">
                  Dosya kimliği: <code>{(result?.file ?? uploadedFile)!.file_id}</code> ·{' '}
                  <strong>{(result?.file ?? uploadedFile)!.filename}</strong> ({formatFileSize((result?.file ?? uploadedFile)!.size_bytes)}, {(result?.file ?? uploadedFile)!.extension.toUpperCase()})
                  {(result?.file ?? uploadedFile)!.character_count > 0 && (
                    <>
                      {' '}· {(result?.file ?? uploadedFile)!.unit_count} {(result?.file ?? uploadedFile)!.unit_label} ·{' '}
                      {(result?.file ?? uploadedFile)!.character_count.toLocaleString('tr-TR')} karakter okundu
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        )}

        {/* Test Çözme Ekranı */}
        {showTest && (
          <div className="test-container">
            <div className="test-header">
              <div className="test-title">
                <GraduationCap size={20} />
                <span>Test: {uploadedFile?.filename}</span>
              </div>
              {!testResult && (
                <button
                  className="test-reset-button"
                  type="button"
                  onClick={handleResetTest}
                  disabled={submitting || questions.length === 0}
                >
                  <RotateCcw size={16} />
                  Sıfırla
                </button>
              )}
            </div>

            {loadingQuestions ? (
              <div className="test-loading">
                <Loader2 className="spin" size={24} />
                <span>Sorular yükleniyor...</span>
              </div>
            ) : questions.length === 0 ? (
              <div className="test-empty">
                <FileText size={32} />
                <p>Henüz soru üretilmedi.</p>
              </div>
            ) : (
              <div className="test-questions">
                {questions.map((q, idx) => (
                  <div key={q.id} className="test-question">
                    <div className="question-number">Soru {idx + 1}</div>
                    <div className="question-text">{q.question_text}</div>
                    <div className="question-options">
                      {q.options.map((opt, optIdx) => {
                        const isSelected = answers[q.id] === optIdx
                        const isCorrect = testResult && opt.is_correct
                        const isWrong = testResult && isSelected && !opt.is_correct

                        return (
                          <label
                            key={opt.id}
                            className={`option-label ${isSelected ? 'selected' : ''} ${isCorrect ? 'correct' : ''} ${isWrong ? 'wrong' : ''}`}
                          >
                            <input
                              type="radio"
                              name={`question-${q.id}`}
                              checked={isSelected}
                              onChange={() => handleAnswerSelect(q.id, optIdx)}
                              disabled={!!testResult}
                            />
                            <span className="option-label-text">{opt.label}</span>
                            <span className="option-text">{opt.text}</span>
                            {testResult && opt.is_correct && <Check size={16} className="check-icon" />}
                          </label>
                        )
                      })}
                    </div>
                    {testResult && (() => {
                      const selectedIdx = answers[q.id]
                      const correctIdx = q.options.findIndex((o) => o.is_correct)
                      const status = selectedIdx === undefined ? 'blank' : selectedIdx === correctIdx ? 'correct' : 'wrong'
                      const optLabel = (i: number) => q.options[i]?.label ?? String.fromCharCode(65 + i)
                      return (
                        <div className={`question-feedback ${status}`}>
                          <div className="feedback-header">
                            <span className={`feedback-badge ${status}`}>
                              {status === 'correct' ? 'Doğru' : status === 'wrong' ? 'Yanlış' : 'Boş'}
                            </span>
                            {status === 'wrong' && selectedIdx !== undefined && (
                              <span className="feedback-answer">Senin cevabın: {optLabel(selectedIdx)}</span>
                            )}
                            {status !== 'correct' && correctIdx >= 0 && (
                              <span className="feedback-answer">Doğru cevap: {optLabel(correctIdx)}</span>
                            )}
                          </div>
                          {(explanations[q.id] || q.explanation) && (
                            <div className="feedback-explanation">
                              <strong>Açıklama:</strong> {explanations[q.id] || q.explanation}
                            </div>
                          )}
                        </div>
                      )
                    })()}
                  </div>
                ))}
              </div>
            )}

            {!testResult && questions.length > 0 && (
              <button
                className="submit-test-button"
                type="button"
                disabled={Object.keys(answers).length !== questions.length || submitting}
                onClick={handleSubmitTest}
              >
                {submitting ? <Loader2 className="spin" size={17} /> : <Check size={17} />}
                {submitting ? 'Gönderiliyor...' : 'Testi Tamamla'}
              </button>
            )}

            {testResult && (
              <div className="test-result">
                <div className="result-header">
                  <h3>Test Sonucu</h3>
                  <div className={`result-grade ${testResult.grade.toLowerCase()}`}>
                    {testResult.grade}
                  </div>
                </div>
                <div className="result-stats">
                  <div className="stat">
                    <span className="stat-label">Toplam Soru</span>
                    <span className="stat-value">{testResult.total_questions}</span>
                  </div>
                  <div className="stat correct">
                    <span className="stat-label">Doğru</span>
                    <span className="stat-value">{testResult.correct_count}</span>
                  </div>
                  <div className="stat wrong">
                    <span className="stat-label">Yanlış</span>
                    <span className="stat-value">{testResult.wrong_count}</span>
                  </div>
                  <div className="stat blank">
                    <span className="stat-label">Boş</span>
                    <span className="stat-value">{testResult.blank_count}</span>
                  </div>
                  <div className="stat score">
                    <span className="stat-label">Puan</span>
                    <span className="stat-value">{testResult.score}%</span>
                  </div>
                </div>
                <button
                  className="submit-test-button"
                  type="button"
                  onClick={handleRetakeTest}
                >
                  <RotateCcw size={17} />
                  Tekrar Çöz
                </button>
              </div>
            )}
          </div>
        )}
        {/* Test Geçmişi Paneli */}
        {showHistory && user && (
          <div className="test-container history-container">
            <div className="test-header">
              <div className="test-title">
                <User size={20} />
                <span>{user.full_name} — Test Geçmişi</span>
              </div>
              <button className="test-reset-button" type="button" onClick={() => setShowHistory(false)}>
                <X size={16} /> Kapat
              </button>
            </div>
            {historyLoading ? (
              <div className="test-loading"><Loader2 className="spin" size={24} /><span>Geçmiş yükleniyor...</span></div>
            ) : !history || history.history.length === 0 ? (
              <div className="test-empty"><FileText size={32} /><p>Henüz tamamlanmış test yok.</p></div>
            ) : (
              <>
                <div className="result-stats">
                  <div className="stat"><span className="stat-label">Toplam Test</span><span className="stat-value">{history.total_tests}</span></div>
                  <div className="stat score"><span className="stat-label">Ortalama</span><span className="stat-value">%{history.average_score.toFixed(1)}</span></div>
                </div>
                <div className="history-list">
                  {history.history.map((item) => (
                    <div key={item.test_id} className="history-item">
                      <div className="history-item-info">
                        <strong>{item.filename}</strong>
                        <small>{item.difficulty} · {item.question_count} soru · {new Date(item.completed_at).toLocaleString('tr-TR')}</small>
                      </div>
                      <div className="history-item-score">
                        <span className={`result-grade ${item.grade.toLowerCase()}`}>{item.grade}</span>
                        <strong>%{item.score}</strong>
                        <small>{item.correct_count}D / {item.wrong_count}Y / {item.blank_count}B</small>
                      </div>
                    </div>
                  ))}
                </div>
              </>
            )}
          </div>
        )}

        <p className="privacy-note">Dosyanız işlenmek üzere yerel FastAPI sunucusuna güvenli şekilde iletilir.</p>
      </section>

      {/* Giriş / Kayıt Modalı */}
      {showAuthModal && (
        <div className="auth-overlay" onClick={() => setShowAuthModal(false)}>
          <div className="auth-modal" onClick={(e) => e.stopPropagation()}>
            <div className="auth-modal-header">
              <h3>{authMode === 'login' ? 'Giriş Yap' : 'Kayıt Ol'}</h3>
              <button type="button" className="remove-file" onClick={() => setShowAuthModal(false)} aria-label="Kapat">
                <X size={18} />
              </button>
            </div>
            <div className="auth-mode-toggle">
              <button type="button" className={authMode === 'login' ? 'active' : ''} onClick={() => setAuthMode('login')}>Giriş Yap</button>
              <button type="button" className={authMode === 'register' ? 'active' : ''} onClick={() => setAuthMode('register')}>Kayıt Ol</button>
            </div>
            {authMode === 'register' && (
              <input
                type="text"
                placeholder="Ad Soyad"
                value={authFullName}
                onChange={(e) => setAuthFullName(e.target.value)}
              />
            )}
            <input
              type="email"
              placeholder="E-posta"
              value={authEmail}
              onChange={(e) => setAuthEmail(e.target.value)}
            />
            <input
              type="password"
              placeholder="Şifre (en az 6 karakter)"
              value={authPassword}
              onChange={(e) => setAuthPassword(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') void handleAuthSubmit() }}
            />
            {authError && <div className="auth-error">{authError}</div>}
            <button className="create-button" type="button" disabled={authLoading} onClick={() => void handleAuthSubmit()}>
              {authLoading ? <Loader2 className="spin" size={17} /> : <LogIn size={17} />}
              {authMode === 'login' ? 'Giriş Yap' : 'Hesap Oluştur'}
            </button>
          </div>
        </div>
      )}
      <footer>Öğrenmenin daha iyi bir yolu. <span>© 2026 Dersmatik</span></footer>
    </main>
  )
}

export default App
