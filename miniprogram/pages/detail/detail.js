// pages/detail/detail.js —— 药材档案 + AI 解读与追问
const api = require('../../utils/api.js')

Page({
  data: {
    pinyin: '',
    zh: '',
    prob: '',
    imageUrl: '',
    profile: null,
    loading: true,
    errMsg: '',
    // AI 解读
    aiText: '',
    aiLines: [],
    aiLoading: false,
    aiError: '',
    // 追问
    question: '',
    asking: false,
    messages: []
  },

  onLoad(options) {
    const pinyin = decodeURIComponent(options.pinyin || '')
    const zh = decodeURIComponent(options.zh || '')
    const prob = decodeURIComponent(options.prob || '')
    this.setData({ pinyin, zh, prob })
    if (zh) {
      wx.setNavigationBarTitle({ title: zh })
    }
    this.loadHerb()
  },

  loadHerb() {
    const { pinyin, zh } = this.data
    if (!pinyin) {
      this.setData({ loading: false, errMsg: '缺少药材参数', profile: null })
      return
    }
    api.request('/api/mp/herb?pinyin=' + encodeURIComponent(pinyin) + '&zh=' + encodeURIComponent(zh))
      .then((body) => {
        const profile = body.profile || null
        const hasContent = profile && (profile.summary || (profile.functions && profile.functions.length))
        this.setData({
          loading: false,
          zh: body.zh || zh,
          imageUrl: api.absUrl(body.image || ''),
          profile: hasContent ? profile : null,
          samples: body.samples || 0
        })
        if (body.zh) {
          wx.setNavigationBarTitle({ title: body.zh })
        }
      })
      .catch((err) => {
        this.setData({ loading: false, errMsg: err.message })
      })
  },

  previewHerb() {
    if (!this.data.imageUrl) return
    wx.previewImage({ urls: [this.data.imageUrl] })
  },

  // ---------------- AI 解读 ----------------
  explain() {
    if (this.data.aiLoading) return
    const { zh, pinyin, prob } = this.data
    this.setData({ aiLoading: true, aiError: '' })
    api.request('/api/mp/llm/explain', {
      method: 'POST',
      data: { zh, pinyin, prob: prob ? parseFloat(prob) / 100 : null },
      timeout: 60000
    })
      .then((body) => {
        const text = (body.text || '').trim()
        const lines = text.split(/\n+/).map((s) => s.trim()).filter((s) => s)
        this.setData({ aiLoading: false, aiText: text, aiLines: lines })
      })
      .catch((err) => {
        this.setData({ aiLoading: false, aiError: err.message || 'AI 生成失败' })
      })
  },

  // ---------------- 追问 ----------------
  onQuestion(e) {
    this.setData({ question: e.detail.value })
  },

  ask() {
    const q = (this.data.question || '').trim()
    if (!q || this.data.asking) return
    const { zh, pinyin, prob, messages } = this.data
    const history = messages.map((m) => ({ role: m.role, content: m.text }))

    messages.push({ role: 'user', text: q })
    this.setData({ messages, question: '', asking: true })

    api.request('/api/mp/llm/chat', {
      method: 'POST',
      data: {
        zh,
        pinyin,
        prob: prob ? parseFloat(prob) / 100 : null,
        question: q,
        history
      },
      timeout: 90000
    })
      .then((body) => {
        const list = this.data.messages.concat([{ role: 'assistant', text: (body.text || '').trim() }])
        this.setData({ messages: list, asking: false })
      })
      .catch((err) => {
        const list = this.data.messages.concat([{ role: 'assistant', text: '（生成失败）' + err.message }])
        this.setData({ messages: list, asking: false })
      })
  },

  goBack() {
    wx.navigateBack({ delta: 1 })
  }
})
