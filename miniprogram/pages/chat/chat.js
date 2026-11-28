// pages/chat/chat.js —— AI 自由问答
const api = require('../../utils/api.js')

const SUGGESTS = ['黄连和黄芩怎么区分？', '泡水喝哪些饮片合适？']

Page({
  data: {
    suggests: SUGGESTS,
    statusReady: false,
    statusText: '检查中…',
    draft: '',
    messages: [],
    busy: false,
    anchor: ''
  },

  onLoad() {
    this.checkStatus()
  },

  checkStatus() {
    api.request('/api/mp/llm/status', { timeout: 10000 })
      .then((d) => {
        this.setData({ statusReady: !!(d && d.ready), statusText: (d && d.ready) ? '就绪' : '未就绪' })
      })
      .catch(() => {
        this.setData({ statusReady: false, statusText: '未连接' })
      })
  },

  onInput(e) {
    this.setData({ draft: e.detail.value })
  },

  onSuggest(e) {
    this.submit(e.currentTarget.dataset.q)
  },

  onClear() {
    this.setData({ messages: [], anchor: '' })
  },

  onSend() {
    this.submit(this.data.draft)
  },

  submit(t) {
    const q = (t || '').trim()
    if (!q || this.data.busy) return
    this.ask(q)
  },

  ask(q) {
    const t = Date.now()
    const a1 = { id: 'u' + t, role: 'user', text: q }
    const a2 = { id: 'a' + t, role: 'assistant', text: '思考中…', loading: true }
    const hist = this.data.messages.map((m) => ({ role: m.role, content: m.text }))
    this.setData({ messages: this.data.messages.concat([a1, a2]), busy: true, draft: '', anchor: 'bottom' })
    // 注意：request() 只认 opts.data，question/history 必须放进 data 里
    api.request('/api/mp/llm/ask', {
      method: 'POST',
      timeout: 300000,
      data: { question: q, history: hist }
    })
      .then((r) => this.finish(r.text || '（无内容）'))
      .catch((e) => this.finish('生成失败：' + ((e && e.message) || '未知错误')))
  },

  finish(text) {
    const list = this.data.messages.slice()
    const last = list[list.length - 1]
    if (last) {
      last.text = text
      last.loading = false
    }
    this.setData({ messages: list, busy: false })
  }
})
